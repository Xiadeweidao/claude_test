"""
Pomodoro Timer - 桌面番茄钟
A clean, modern Pomodoro timer built with Python tkinter.
"""

import tkinter as tk
from tkinter import ttk, messagebox
import time
import math
import json
import os

try:
    from winsound import PlaySound, SND_ALIAS, SND_ASYNC
    HAS_WINSOUND = True
except ImportError:
    HAS_WINSOUND = False

try:
    from plyer import notification
    HAS_PLYER = True
except ImportError:
    HAS_PLYER = False


CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'pomodoro_config.json')

DEFAULT_CONFIG = {
    'work_time': 25 * 60,
    'short_break': 5 * 60,
    'long_break': 15 * 60,
    'long_break_interval': 4,
    'daily_goal': 8,
    'volume': 0.7,
    'always_on_top': False,
    'minimize_to_tray': False,
}


class PomodoroTimer:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title('[P] 番茄钟')
        self.root.geometry('420x580')
        self.root.resizable(False, False)
        self.root.configure(bg='#f5f0eb')

        self.config = self.load_config()

        self.root.attributes('-topmost', self.config.get('always_on_top', False))

        self.state = 'idle'  # idle, running, paused
        self.mode = 'work'   # work, short_break, long_break
        self.time_left = self.config['work_time']
        self.total_time = self.config['work_time']
        self.sessions_completed = 0

        self._timer_id = None
        self._anim_id = None
        self.angle = 0

        self.colors = {
            'bg': '#f5f0eb',
            'fg': '#2d2d2d',
            'accent': '#e74c3c',
            'accent_break': '#27ae60',
            'light': '#ffffff',
            'gray': '#bdc3c7',
            'dark_gray': '#7f8c8d',
            'highlight': '#fdf6f0',
        }

        self.setup_ui()
        self.setup_menu()
        self.update_display()
        self.update_title()

        self.root.protocol('WM_DELETE_WINDOW', self.on_closing)
        self.root.bind('<space>', lambda e: self.toggle_timer())
        self.root.bind('<Escape>', lambda e: self.reset_timer())
        self.root.bind('<Control-n>', lambda e: self.skip_session())

    def load_config(self):
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                    saved = json.load(f)
                merged = DEFAULT_CONFIG.copy()
                merged.update(saved)
                return merged
            except Exception:
                return DEFAULT_CONFIG.copy()
        return DEFAULT_CONFIG.copy()

    def save_config(self):
        try:
            with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
                json.dump(self.config, f, indent=2, ensure_ascii=False)
        except Exception:
            pass

    def setup_ui(self):
        # --- Header ---
        header = tk.Frame(self.root, bg=self.colors['bg'], height=60)
        header.pack(fill='x', padx=20, pady=(15, 0))

        self.title_label = tk.Label(
            header, text='专注工作', font=('Microsoft YaHei', 11),
            bg=self.colors['bg'], fg=self.colors['dark_gray']
        )
        self.title_label.pack(side='left')

        self.sessions_label = tk.Label(
            header, text='今日: 0/8', font=('Microsoft YaHei', 10),
            bg=self.colors['bg'], fg=self.colors['gray']
        )
        self.sessions_label.pack(side='right')

        # --- Canvas for circular timer ---
        self.canvas_size = 280
        self.canvas = tk.Canvas(
            self.root, width=self.canvas_size, height=self.canvas_size,
            bg=self.colors['bg'], highlightthickness=0
        )
        self.canvas.pack(pady=(10, 5))

        self.center = self.canvas_size // 2
        self.radius = 110
        self.progress_radius = 100

        # Outer ring (track)
        self.canvas.create_oval(
            self.center - self.radius, self.center - self.radius,
            self.center + self.radius, self.center + self.radius,
            outline=self.colors['gray'], width=4, tags='track'
        )

        # Progress arc — created programmatically in update_display
        self.progress_arc = self.canvas.create_arc(
            self.center - self.progress_radius, self.center - self.progress_radius,
            self.center + self.progress_radius, self.center + self.progress_radius,
            start=90, extent=0,
            outline='', width=8, style='arc',
            tags='progress'
        )

        # Timer text
        self.time_text = self.canvas.create_text(
            self.center, self.center - 25,
            text='25:00', font=('Consolas', 48, 'bold'),
            fill=self.colors['fg'], tags='time'
        )

        # Mode label
        self.mode_text = self.canvas.create_text(
            self.center, self.center + 25,
            text='WORK', font=('Consolas', 10, 'bold'),
            fill=self.colors['accent'], tags='mode'
        )

        # --- Controls ---
        control_frame = tk.Frame(self.root, bg=self.colors['bg'])
        control_frame.pack(pady=(5, 10))

        self.start_btn = self.create_button(
            control_frame, '> 开始', self.toggle_timer,
            self.colors['accent'], self.colors['light'], width=14
        )
        self.start_btn.pack(side='left', padx=4)

        self.reset_btn = self.create_button(
            control_frame, '↺  重置', self.reset_timer,
            self.colors['dark_gray'], self.colors['light'], width=10
        )
        self.reset_btn.pack(side='left', padx=4)

        self.skip_btn = self.create_button(
            control_frame, '⏭  跳过', self.skip_session,
            self.colors['gray'], self.colors['fg'], width=10
        )
        self.skip_btn.pack(side='left', padx=4)

        # --- Progress bar ---
        self.progress_bar_frame = tk.Frame(self.root, bg=self.colors['bg'], height=4)
        self.progress_bar_frame.pack(fill='x', padx=40, pady=(0, 5))

        self.progress_bar = tk.Canvas(
            self.progress_bar_frame, height=4, bg=self.colors['bg'],
            highlightthickness=0
        )
        self.progress_bar.pack(fill='x')

        self.progress_bar.bind('<Configure>', self._on_progress_bar_resize)
        self._progress_bar_width = 0

        # --- Stats ---
        stats_frame = tk.Frame(self.root, bg=self.colors['bg'])
        stats_frame.pack(fill='x', padx=40, pady=(5, 0))

        stats_inner = tk.Frame(stats_frame, bg=self.colors['highlight'],
                                relief='flat', bd=1)
        stats_inner.pack(fill='x', ipady=8)

        # Session counter
        session_row = tk.Frame(stats_inner, bg=self.colors['highlight'])
        session_row.pack(fill='x', padx=15, pady=(6, 2))

        tk.Label(
            session_row, text='完成番茄', font=('Microsoft YaHei', 9),
            bg=self.colors['highlight'], fg=self.colors['dark_gray']
        ).pack(side='left')

        self.session_count_label = tk.Label(
            session_row, text='0', font=('Microsoft YaHei', 14, 'bold'),
            bg=self.colors['highlight'], fg=self.colors['accent']
        )
        self.session_count_label.pack(side='right')

        # Focus time
        time_row = tk.Frame(stats_inner, bg=self.colors['highlight'])
        time_row.pack(fill='x', padx=15, pady=(2, 6))

        tk.Label(
            time_row, text='总专注时间', font=('Microsoft YaHei', 9),
            bg=self.colors['highlight'], fg=self.colors['dark_gray']
        ).pack(side='left')

        self.focus_time_label = tk.Label(
            time_row, text='0m', font=('Microsoft YaHei', 12, 'bold'),
            bg=self.colors['highlight'], fg=self.colors['fg']
        )
        self.focus_time_label.pack(side='right')

    def setup_menu(self):
        menubar = tk.Menu(self.root, bg=self.colors['bg'], fg=self.colors['fg'],
                          activebackground=self.colors['accent'],
                          activeforeground=self.colors['light'])
        self.root.config(menu=menubar)

        timer_menu = tk.Menu(menubar, tearoff=0, bg=self.colors['light'],
                             fg=self.colors['fg'], font=('Microsoft YaHei', 9))
        menubar.add_cascade(label='番茄钟', menu=timer_menu)
        timer_menu.add_command(label='重置', command=self.reset_timer,
                               accelerator='Esc')
        timer_menu.add_command(label='跳过当前', command=self.skip_session,
                               accelerator='Ctrl+N')
        timer_menu.add_separator()
        timer_menu.add_command(label='退出', command=self.on_closing)

        settings_menu = tk.Menu(menubar, tearoff=0, bg=self.colors['light'],
                                fg=self.colors['fg'], font=('Microsoft YaHei', 9))
        menubar.add_cascade(label='设置', menu=settings_menu)
        settings_menu.add_command(label='偏好设置...', command=self.open_settings)
        settings_menu.add_separator()
        self.topmost_var = tk.BooleanVar(value=self.config.get('always_on_top', False))
        settings_menu.add_checkbutton(
            label='窗口置顶', variable=self.topmost_var,
            command=self.toggle_topmost
        )

        about_menu = tk.Menu(menubar, tearoff=0, bg=self.colors['light'],
                              fg=self.colors['fg'], font=('Microsoft YaHei', 9))
        menubar.add_cascade(label='关于', menu=about_menu)
        about_menu.add_command(label='关于番茄钟', command=self.show_about)

    def create_button(self, parent, text, command, bg=None, fg='#ffffff', width=10):
        if bg is None:
            bg = self.colors['accent_break']
        btn = tk.Button(parent, text=text, command=command, width=width,
                        bg=bg, fg=fg,
                        font=('Microsoft YaHei', 10),
                        bd=0, padx=10, pady=6, cursor='hand2',
                        activebackground=self._darken(bg, 0.15),
                        activeforeground=fg, relief='flat')
        return btn

    def _darken(self, hex_color, factor=0.15):
        hex_color = hex_color.lstrip('#')
        r, g, b = int(hex_color[:2], 16), int(hex_color[2:4], 16), int(hex_color[4:], 16)
        r = max(0, int(r * (1 - factor)))
        g = max(0, int(g * (1 - factor)))
        b = max(0, int(b * (1 - factor)))
        return f'#{r:02x}{g:02x}{b:02x}'

    def _on_progress_bar_resize(self, event):
        self._progress_bar_width = event.width

    def toggle_timer(self):
        if self.state == 'idle' or self.state == 'paused':
            self.start_timer()
        elif self.state == 'running':
            self.pause_timer()

    def start_timer(self):
        self.state = 'running'
        self._last_tick = time.time()
        self.start_btn.config(text='⏸  暂停')
        self.run_timer()
        self.start_pulse()

    def pause_timer(self):
        if self._timer_id:
            self.root.after_cancel(self._timer_id)
            self._timer_id = None
        if self._anim_id:
            self.root.after_cancel(self._anim_id)
            self._anim_id = None
        self.state = 'paused'
        self.start_btn.config(text='▶  继续')

    def reset_timer(self):
        if self._timer_id:
            self.root.after_cancel(self._timer_id)
            self._timer_id = None
        if self._anim_id:
            self.root.after_cancel(self._anim_id)
            self._anim_id = None

        self.state = 'idle'

        if self.mode == 'work':
            self.time_left = self.config['work_time']
            self.total_time = self.config['work_time']
        elif self.mode == 'short_break':
            self.time_left = self.config['short_break']
            self.total_time = self.config['short_break']
        else:
            self.time_left = self.config['long_break']
            self.total_time = self.config['long_break']

        self.start_btn.config(text='▶  开始')
        self.update_display()
        self.update_title()

    def skip_session(self):
        self.pause_timer()
        self.session_complete()

    def run_timer(self):
        if self.state != 'running':
            return

        current_time = time.time()

        if not hasattr(self, '_last_tick'):
            self._last_tick = current_time

        elapsed = current_time - self._last_tick
        self._last_tick = current_time

        self.time_left -= elapsed

        if self.time_left <= 0:
            self.time_left = 0
            self.update_display()
            self.session_complete()
            return

        self.update_display()
        self.update_title()

        self._timer_id = self.root.after(100, self.run_timer)

    def session_complete(self):
        self.state = 'idle'
        if self._timer_id:
            self.root.after_cancel(self._timer_id)
            self._timer_id = None
        if self._anim_id:
            self.root.after_cancel(self._anim_id)
            self._anim_id = None

        self.play_notification()

        if self.mode == 'work':
            self.sessions_completed += 1
            self.save_config()

            # Determine break type
            if self.sessions_completed % self.config['long_break_interval'] == 0:
                self.mode = 'long_break'
                self.time_left = self.config['long_break']
                self.total_time = self.config['long_break']
            else:
                self.mode = 'short_break'
                self.time_left = self.config['short_break']
                self.total_time = self.config['short_break']

            self.canvas.itemconfig(self.mode_text, text='BREAK')
            self.title_label.config(text='休息时间')
            self.show_notification('番茄完成！', '做得很好！休息一下吧 ☕')
        else:
            self.mode = 'work'
            self.time_left = self.config['work_time']
            self.total_time = self.config['work_time']
            self.canvas.itemconfig(self.mode_text, text='WORK')
            self.title_label.config(text='专注工作')
            self.show_notification('休息结束', '该继续工作了！')

        self.start_btn.config(text='▶  开始')
        self.update_display()
        self.update_title()

    def update_display(self):
        mins = int(self.time_left // 60)
        secs = int(self.time_left % 60)
        time_str = f'{mins:02d}:{secs:02d}'

        self.canvas.itemconfig(self.time_text, text=time_str)

        # Progress arc
        if self.total_time > 0:
            progress = 1 - (self.time_left / self.total_time)
            extent = -progress * 360

            if self.mode == 'work':
                color = self.colors['accent']
            else:
                color = self.colors['accent_break']

            self.canvas.itemconfig(self.progress_arc, extent=extent,
                                    outline=color)

        # Progress bar
        self._update_progress_bar()

        # Sessions
        self.session_count_label.config(text=str(self.sessions_completed))

        total_focus = self.sessions_completed * (self.config['work_time'] // 60)
        self.focus_time_label.config(text=f'{total_focus}m')

        goal = self.config.get('daily_goal', 8)
        self.sessions_label.config(text=f'今日: {self.sessions_completed}/{goal}')

    def _update_progress_bar(self):
        self.progress_bar.delete('fill')
        if self.total_time > 0:
            w = self._progress_bar_width
            if w > 0:
                progress = 1 - (self.time_left / self.total_time)
                fill_w = int(w * progress)
                color = self.colors['accent'] if self.mode == 'work' else self.colors['accent_break']
                self.progress_bar.create_rectangle(
                    0, 0, fill_w, 4, fill=color, outline='', tags='fill'
                )

    def update_title(self):
        if self.state == 'running' and self.mode == 'work':
            mins = int(self.time_left // 60)
            secs = int(self.time_left % 60)
            self.root.title(f'[P] {mins:02d}:{secs:02d} - 番茄钟')
        else:
            self.root.title('[P] 番茄钟')

    def start_pulse(self):
        """Subtle pulsing animation on the progress arc when running."""
        if self.state != 'running':
            return

        # Slight width variation for a "live" feeling
        base_width = 8
        variation = int(2 * math.sin(self.angle))
        width = base_width + variation

        self.canvas.itemconfig(self.progress_arc, width=width)

        self.angle += 0.1
        self._anim_id = self.root.after(50, self.start_pulse)

    def play_notification(self):
        if HAS_WINSOUND:
            try:
                PlaySound('SystemExclamation', SND_ALIAS | SND_ASYNC)
            except Exception:
                pass

    def show_notification(self, title, message):
        if HAS_PLYER:
            try:
                notification.notify(title=title, message=message, timeout=5)
                return
            except Exception:
                pass

        # Fallback: flash window
        self.root.attributes('-topmost', True)
        self.root.attributes('-topmost', self.config.get('always_on_top', False))

        # Also show a simple messagebox if window is minimized or not focused
        try:
            if self.root.state() == 'iconic':
                self.root.deiconify()
        except Exception:
            pass

    def open_settings(self):
        self.pause_timer()
        SettingsDialog(self.root, self)

    def toggle_topmost(self):
        self.config['always_on_top'] = self.topmost_var.get()
        self.root.attributes('-topmost', self.config['always_on_top'])
        self.save_config()

    def show_about(self):
        messagebox.showinfo(
            '关于番茄钟',
            '🍅 Pomodoro Timer\n\n'
            '版本 1.0\n\n'
            '番茄工作法：25分钟专注工作，\n'
            '5分钟短暂休息，每4个番茄\n'
            '一次15分钟长休息。\n\n'
            '快捷键:\n'
            '  Space - 开始/暂停\n'
            '  Esc   - 重置\n'
            '  Ctrl+N - 跳过当前'
        )

    def on_closing(self):
        if self.state == 'running':
            result = messagebox.askyesno(
                '确认退出',
                '计时器正在运行，确定要退出吗？'
            )
            if not result:
                return
        self.save_config()
        self.root.destroy()

    def run(self):
        self.root.mainloop()


class SettingsDialog:
    def __init__(self, parent, app):
        self.app = app
        self.dialog = tk.Toplevel(parent)
        self.dialog.title('偏好设置')
        self.dialog.geometry('380x340')
        self.dialog.resizable(False, False)
        self.dialog.configure(bg='#f5f0eb')
        self.dialog.transient(parent)
        self.dialog.grab_set()

        main = tk.Frame(self.dialog, bg='#f5f0eb', padx=25, pady=20)
        main.pack(fill='both', expand=True)

        tk.Label(main, text='偏好设置', font=('Microsoft YaHei', 14, 'bold'),
                 bg='#f5f0eb', fg='#2d2d2d').pack(anchor='w', pady=(0, 15))

        fields = [
            ('work_time', '工作时长 (分钟)', 25),
            ('short_break', '短休息 (分钟)', 5),
            ('long_break', '长休息 (分钟)', 15),
            ('long_break_interval', '长休息间隔 (番茄数)', 4),
            ('daily_goal', '每日目标 (番茄数)', 8),
        ]

        self.entries = {}
        for key, label, default in fields:
            row = tk.Frame(main, bg='#f5f0eb')
            row.pack(fill='x', pady=4)

            tk.Label(row, text=label, font=('Microsoft YaHei', 10),
                     bg='#f5f0eb', fg='#2d2d2d', width=20, anchor='w').pack(side='left')

            current_val = self.app.config.get(key, default)
            var = tk.StringVar(value=str(current_val // 60 if key in ('work_time', 'short_break', 'long_break') else current_val))

            entry = tk.Entry(row, textvariable=var, width=8, justify='center',
                              font=('Consolas', 10), bd=1, relief='solid')
            entry.pack(side='right')
            self.entries[key] = (var, key in ('work_time', 'short_break', 'long_break'))

        # Buttons
        btn_frame = tk.Frame(main, bg='#f5f0eb')
        btn_frame.pack(fill='x', pady=(15, 0))

        def save():
            try:
                for key, (var, is_time) in self.entries.items():
                    val = int(var.get())
                    if is_time:
                        val = max(1, val) * 60
                    else:
                        val = max(1, val)
                    self.app.config[key] = val

                self.app.save_config()

                # Reset current timer with new values
                if self.app.mode == 'work':
                    self.app.time_left = self.app.config['work_time']
                    self.app.total_time = self.app.config['work_time']
                elif self.app.mode == 'short_break':
                    self.app.time_left = self.app.config['short_break']
                    self.app.total_time = self.app.config['short_break']
                else:
                    self.app.time_left = self.app.config['long_break']
                    self.app.total_time = self.app.config['long_break']

                self.app.state = 'idle'
                self.app.start_btn.config(text='▶  开始')
                self.app.update_display()
                self.app.update_title()
                self.dialog.destroy()
            except ValueError:
                messagebox.showerror('输入错误', '请输入有效的数字', parent=self.dialog)

        ttk.Button(btn_frame, text='保存', command=save, width=10).pack(side='right', padx=(5, 0))
        ttk.Button(btn_frame, text='取消', command=self.dialog.destroy, width=10).pack(side='right')

        self.dialog.wait_window()


if __name__ == '__main__':
    app = PomodoroTimer()
    app.run()
