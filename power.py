"""Read the lid switch, including when an external display prevents sleep."""
import plistlib
import subprocess


def lid_closed():
    try:
        result = subprocess.run(
            ['/usr/sbin/ioreg', '-r', '-k', 'AppleClamshellState', '-d', '1', '-a'],
            capture_output=True, timeout=0.5, check=True)
        for item in plistlib.loads(result.stdout):
            if 'AppleClamshellState' in item:
                return bool(item['AppleClamshellState'])
    except (OSError, subprocess.SubprocessError, plistlib.InvalidFileException):
        pass  # NSWorkspace sleep observer remains the primary fallback.
    return False
