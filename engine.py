"""Timer and durable Markdown outbox. No macOS/UI dependencies."""

from copy import deepcopy
from datetime import datetime, timedelta
import json
import math
import os
from pathlib import Path
import re
import tempfile
import time


DEFAULT_DESTINATION = Path('/Users/kyle/Developer/Brain/raw-source/pomodoro')


class Engine:
    def __init__(self, support, destination=DEFAULT_DESTINATION, clock=time.monotonic,
                 now=lambda: datetime.now().astimezone()):
        self.support = Path(support)
        self.destination = Path(destination)
        self.clock, self.now = clock, now
        self.support.mkdir(parents=True, exist_ok=True)
        self.path = self.support / 'state.json'
        self.state = (json.loads(self.path.read_text()) if self.path.exists() else {
            'settings': {'task': '', 'minutes': 25},
            'active': None, 'pending': [],
        })
        self.anchor = None
        self.recovered = bool(self.state['active'])
        if self.recovered:
            # A crash is not focused time. End at the last durable checkpoint.
            self.finish('interrupted', recovered=True)

    def commit(self, state):
        fd, name = tempfile.mkstemp(prefix='.state-', dir=self.support)
        try:
            with os.fdopen(fd, 'w') as f:
                json.dump(state, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(name, self.path)
        finally:
            if os.path.exists(name):
                os.unlink(name)
        self.state = state

    @property
    def active(self):
        return self.state['active']

    @property
    def settings(self):
        return self.state['settings']

    def configure(self, task, minutes):
        minutes = float(minutes)
        if not math.isfinite(minutes) or not 1 / 60 <= minutes <= 180:
            raise ValueError('Duration must be between 1 second and 180 minutes.')
        if '\n' in task or '\r' in task:
            raise ValueError('The task must fit on one line.')
        if len(task) > 200:
            raise ValueError('The task can be up to 200 characters.')
        state = deepcopy(self.state)
        state['settings'] = {'task': task.strip(), 'minutes': minutes}
        self.commit(state)

    def start(self):
        if self.active:
            raise ValueError('A session is already running.')
        if not self.settings['task']:
            raise ValueError('Enter a task before starting.')
        state = deepcopy(self.state)
        state['active'] = {
            **self.settings, 'start': self.now().isoformat(), 'elapsed': 0,
            'target': self.settings['minutes'] * 60,
        }
        self.commit(state)
        self.anchor = self.clock()

    def elapsed(self):
        if not self.active:
            return 0
        if self.anchor is None:
            return self.active['elapsed']
        return min(self.active['target'], max(0, self.clock() - self.anchor))

    def remaining(self):
        return max(0, self.active['target'] - self.elapsed()) if self.active else self.settings['minutes'] * 60

    def checkpoint(self):
        if self.active:
            state = deepcopy(self.state)
            state['active']['elapsed'] = self.elapsed()
            self.commit(state)

    def finish(self, status='interrupted', recovered=False):
        if not self.active:
            return False
        if status not in ('completed', 'interrupted'):
            raise ValueError('Invalid session status')
        session = self.active
        elapsed = session['elapsed'] if recovered else self.elapsed()
        if status == 'completed':
            if elapsed + 0.001 < session['target']:
                raise ValueError('The session has not ended yet.')
            elapsed = session['target']
        start = datetime.fromisoformat(session['start'])
        end = start + timedelta(seconds=elapsed)
        quote = lambda value: json.dumps(value, ensure_ascii=False)
        text = ('```\n'
                f'session_name: {quote(session["task"])}\n'
                f'date: {start:%Y-%m-%d}\n'
                f'start_time: "{start:%H:%M:%S}"\n'
                f'end_time: "{end:%H:%M:%S}"\n'
                f'duration: {round(elapsed / 60, 4):g}\n'
                f'status: {status}\n'
                '```\n')
        safe = re.sub(r'[\x00-\x1f/\\:*?"<>|`]', '-', session['task']).strip(' .-')[:90] or 'Session'
        name = f'{safe} - {start:%Y-%m-%d %H-%M-%S-%f}.md'
        state = deepcopy(self.state)
        state['pending'].append({'filename': name, 'text': text})
        state['active'] = None
        # Commit completion before delivery: a failed destination never loses a session.
        self.commit(state)
        self.anchor = None
        return True

    def flush(self):
        """Publish complete files atomically, without replacing existing raw sources."""
        while self.state['pending']:
            item = self.state['pending'][0]
            if not self.destination.is_dir():
                raise OSError(f'Log folder not found: {self.destination}')
            target = self.destination / item['filename']
            data = item['text'].encode('utf-8')
            if target.exists():
                if target.read_bytes() != data:
                    # Persist a fresh timestamp before retry, never overwrite a collision.
                    state = deepcopy(self.state)
                    state['pending'][0]['filename'] = target.stem + f'-{time.time_ns()}.md'
                    self.commit(state)
                    continue
            else:
                fd, name = tempfile.mkstemp(prefix='.pomodoro-', suffix='.tmp', dir=self.destination)
                try:
                    with os.fdopen(fd, 'wb') as f:
                        f.write(data)
                        f.flush()
                        os.fsync(f.fileno())
                    try:
                        os.link(name, target)
                    except FileExistsError:
                        continue
                finally:
                    os.unlink(name)
            state = deepcopy(self.state)
            state['pending'].pop(0)
            self.commit(state)


def format_remaining(seconds):
    seconds = max(0, math.ceil(seconds))
    return f'{seconds // 60:02d}:{seconds % 60:02d}'
