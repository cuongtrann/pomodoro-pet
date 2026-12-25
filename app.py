"""A small native AppKit desktop pet; launch through Pomodoro Pet.app."""

import ctypes
import fcntl
import logging
import math
import os
import random
from pathlib import Path
import time

import AppKit as A
import Foundation as F
import objc
from objc import super
from PyObjCTools import AppHelper

from engine import Engine, DEFAULT_DESTINATION, format_remaining
from power import lid_closed


SUPPORT = Path(os.environ.get('POMODORO_SUPPORT', Path.home() / 'Library/Application Support/Pomodoro Pet'))
WIDTH, HEIGHT = 384, 414
STEM_HEADROOM = 24
PET_SCALE = 0.72
SIZE_KEY = 'PetSizePercent'
HINT_WIDTH, HINT_HEIGHT = 124, 35
MIN_SIZE, MAX_SIZE = 20, 150
ALARM_BEATS = 3
INK = '#211c35'
CREAM = '#fff6dc'
RED = '#f0392d'
GREEN = '#59cc44'
PURPLE = '#1b153d'
def color(value):
    value = value.lstrip('#')
    return A.NSColor.colorWithSRGBRed_green_blue_alpha_(
        int(value[0:2], 16) / 255, int(value[2:4], 16) / 255,
        int(value[4:6], 16) / 255, 1)


GOLD = '#ffe269'


def register_font():
    core = ctypes.CDLL('/System/Library/Frameworks/CoreText.framework/CoreText')
    register = core.CTFontManagerRegisterFontsForURL
    register.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p]
    register.restype = ctypes.c_bool
    url = F.NSURL.fileURLWithPath_(str(Path(__file__).with_name('Jersey10-Regular.ttf')))
    register(objc.pyobjc_id(url), 1, None)


def game_font(size):
    return A.NSFont.fontWithName_size_('Jersey10-Regular', size) or A.NSFont.boldSystemFontOfSize_(size)


def rect(x, y, w, h, fill):
    color(fill).set()
    A.NSRectFill(((x, y), (w, h)))


def loadSound(path):
    if path.is_file():
        return A.NSSound.alloc().initWithContentsOfFile_byReference_(str(path), False)
    return None


def tomato_menu_icon():
    icon = A.NSImage.alloc().initWithSize_((16, 16))
    icon.lockFocusFlipped_(True)
    try:
        for x, y, w, h in [(7, 0, 2, 5), (4, 3, 8, 2), (3, 5, 10, 2),
                           (1, 7, 14, 6), (3, 13, 10, 2), (5, 15, 6, 1)]:
            rect(x, y, w, h, '#000000')
    finally:
        icon.unlockFocus()
    icon.setTemplate_(True)
    icon.setAccessibilityDescription_('Pomodoro Pet')
    return icon


class ResetControl(A.NSButton):
    def isFlipped(self):
        return True

    def resetCursorRects(self):
        if not self.isHidden():
            self.addCursorRect_cursor_(self.bounds(), A.NSCursor.pointingHandCursor())

    def drawRect_(self, dirty):
        ink = GOLD if self.isHighlighted() or getattr(self, 'hovered', False) else CREAM
        pattern = (
            '...#.......',
            '..#####....',
            '.###...##..',
            '###......#.',
            '..#......##',
            '.........##',
            '.##......##',
            '..#......#.',
            '..##...##..',
            '....####...',
        )
        for y, row in enumerate(pattern):
            for x, pixel in enumerate(row):
                if pixel == '#':
                    rect(6 + 2*x, 4 + 2*y, 2, 2, ink)

    def acceptsFirstMouse_(self, event):
        return True


class MinutesFormatter(F.NSFormatter):
    def stringForObjectValue_(self, seconds):
        return format_remaining(float(seconds)) if seconds not in (None, '') else ''

    def getObjectValue_forString_errorDescription_(self, output, value, error):
        minutes, sep, seconds = value.partition(':')
        if (sep and len(minutes) in (2, 3) and len(seconds) == 2
                and minutes.isascii() and minutes.isdecimal()
                and seconds.isascii() and seconds.isdecimal()):
            total = int(minutes) * 60 + int(seconds)
            if int(seconds) < 60 and (0 < total <= 180 * 60 or (total == 0 and getattr(self, 'showingCompletion', False))):
                return True, total, None
        return False, None, 'Use 00:01–180:00.'


class DurationEditor(A.NSTextView):
    def insertText_(self, text):
        self.insertText_replacementRange_(text, self.selectedRange())

    def insertText_replacementRange_(self, text, selection):
        if isinstance(text, F.NSAttributedString):
            text = text.string()
        if not text or not text.isascii() or not text.isdecimal():
            return
        value = str(self.string())
        location, length = selection
        if location > len(value):
            location, length = self.selectedRange()
        digits = [i for i, char in enumerate(value) if char != ':']
        first = sum(i < location for i in digits)
        if location == 0 and length == len(value) and len(text) in (4, 5):
            self.replaceAndSelect_(text[:-2] + ':' + text[-2:], len(text) + 1)
            return
        if first + len(text) > len(digits):
            return
        updated = list(value)
        for i, char in zip(digits[first:], text):
            updated[i] = char
        end = first + len(text)
        caret = digits[end] if end < len(digits) else len(value)
        self.replaceAndSelect_(''.join(updated), caret)

    @objc.python_method
    def replaceAndSelect_(self, value, caret):
        super().insertText_replacementRange_(value, (0, len(self.string())))
        self.setSelectedRange_((caret, 0))

    def deleteBackward_(self, sender):
        self.clearDigits_(True)

    def deleteForward_(self, sender):
        self.clearDigits_(False)

    @objc.python_method
    def clearDigits_(self, backward):
        location, length = self.selectedRange()
        indexes = range(location, location + length)
        value = list(self.string())
        if not length:
            step = -1 if backward else 1
            point = location - 1 if backward else location
            if 0 <= point < len(value) and value[point] == ':':
                point += step
            indexes = (point,)
        digits = [i for i in indexes if 0 <= i < len(value) and value[i] != ':']
        if digits:
            for i in digits:
                value[i] = '0'
            self.replaceAndSelect_(''.join(value), digits[0])

    def paste_(self, sender):
        text = A.NSPasteboard.generalPasteboard().stringForType_(A.NSPasteboardTypeString) or ''
        self.insertText_replacementRange_(text.replace(':', '') if text.count(':') == 1 else text,
                                          self.selectedRange())


class PetPanel(A.NSPanel):
    def canBecomeKeyWindow(self):
        return True

    def canBecomeMainWindow(self):
        return True


class CenteredField(A.NSTextField):
    def isFlipped(self):
        return True

    def resetCursorRects(self):
        if self.isEditable():
            self.addCursorRect_cursor_(self.bounds(), A.NSCursor.IBeamCursor())

    def mouseDown_(self, event):
        if self.isEditable() and self.currentEditor() is None:
            delegate = self.delegate()
            if delegate is not None:
                delegate.playClick()
        super().mouseDown_(event)

    def drawRect_(self, dirty):
        if self.currentEditor() is not None:
            super().drawRect_(dirty)
            return
        # Center the resting label on the same line as the field editor.
        style = A.NSMutableParagraphStyle.alloc().init()
        style.setAlignment_(A.NSTextAlignmentCenter)
        style.setLineBreakMode_(A.NSLineBreakByTruncatingTail)
        text = F.NSAttributedString.alloc().initWithString_attributes_(
            self.stringValue() or getattr(self, 'restingPlaceholder', ''), {
                A.NSFontAttributeName: self.font(),
                A.NSForegroundColorAttributeName: self.textColor(),
                A.NSParagraphStyleAttributeName: style,
            })
        size = text.size()
        bounds = self.bounds().size
        width = min(bounds.width - 4, size.width)
        x = (bounds.width - width) / 2
        y = (bounds.height - size.height) / 2 + getattr(self, "restingOffset", 0)
        if size.width > width:
            text.drawWithRect_options_(((x, y), (width, size.height)),
                                       A.NSStringDrawingUsesLineFragmentOrigin |
                                       A.NSStringDrawingTruncatesLastVisibleLine)
        else:
            text.drawAtPoint_((x, y))

    def acceptsFirstMouse_(self, event):
        return True

class StemControl(A.NSButton):
    def isFlipped(self):
        return True

    def resetCursorRects(self):
        self.addCursorRect_cursor_(self.bounds(), A.NSCursor.pointingHandCursor())

    @objc.python_method
    def stemPose(self):
        depth = getattr(self, 'depth', 0)
        lift = getattr(self, 'hoverAmount', 0) * (1 - depth / 16)
        return depth, lift, 1.10 * (1 + lift * .20)

    @objc.python_method
    def stemRowY(self, row, depth, lift, scale):
        compressed = row * 4 * (92 - depth) / 92 + depth
        return round((STEM_HEADROOM + 82 + (compressed - 82) * scale - lift * 3) / 2) * 2

    @objc.python_method
    def tipInWindow(self):
        return self.convertPoint_toView_((81, self.stemRowY(2, *self.stemPose())), None)

    def drawRect_(self, dirty):
        A.NSGraphicsContext.currentContext().setShouldAntialias_(False)
        # Compress toward the base of the leaves, keeping the crown attached.
        depth, lift, scale = self.stemPose()

        def tile(x, y, w, h, fill):
            def horizontal(column):
                return round((80 + ((column - 34) * 4 - 60) * scale) / 2) * 2

            left, right = horizontal(x), horizontal(x + w)
            top = self.stemRowY(y, depth, lift, scale)
            bottom = self.stemRowY(y + h, depth, lift, scale)
            rect(left, top, right - left, bottom - top, fill)

        # A bent tomato stalk and a five-point calyx, outlined in ink.
        pattern = (
            "...............###............",
            ".............##gg#............",
            "............#ggg#.............",
            "...........#gg##..............",
            "...........#gg#...............",
            "..###......#gg#.........###...",
            "..#ll##....#gg#.......##lg#...",
            "...#lll##..#gg#....###llg#....",
            "....#llll###gg#####llllg#.....",
            ".....#llllllggllllllgg##......",
            "......##llllllhlllll##........",
            ".......##glllhhlllg##.........",
            ".....##glllhllhlllllg##.......",
            "...##gllllhlllggllllllg##.....",
            "..#ggggg##llllg###llllggg#....",
            "..######.#lllg#...########....",
            ".........#llg#................",
            "..........#lg#................",
            "...........##.................",
        )
        if getattr(self, 'hovered', False):
            palette = {'#': INK, 'g': '#398f48', 'l': '#89cf4d', 'h': '#c5ef76'}
        else:
            palette = {'#': INK, 'g': '#258046', 'l': '#67bd40', 'h': '#addb57'}
        for row, line in enumerate(pattern):
            for col, mark in enumerate(line):
                if mark != '.':
                    tile(col + 34, row + 2, 1, 1, palette[mark])
        if self.target().engine.active:
            tile(49, 3, 2, 1, GOLD)

    def setHovering_(self, hovering):
        self.hovered = hovering
        timer = getattr(self, 'hoverTimer', None)
        if timer is not None:
            timer.invalidate()
        self.hoverAmount = getattr(self, 'hoverAmount', 0)
        self.hoverFrom = self.hoverAmount
        self.hoverTo = float(hovering)
        self.hoverStarted = time.monotonic()
        self.hoverTimer = F.NSTimer.timerWithTimeInterval_target_selector_userInfo_repeats_(
            1 / 60, self, 'animateHover:', None, True)
        F.NSRunLoop.mainRunLoop().addTimer_forMode_(self.hoverTimer, F.NSRunLoopCommonModes)
        self.setNeedsDisplay_(True)

    def animateHover_(self, timer):
        t = min(1, (time.monotonic() - self.hoverStarted) / .16)
        eased = t * t * (3 - 2 * t)
        self.hoverAmount = self.hoverFrom + (self.hoverTo - self.hoverFrom) * eased
        if t >= 1:
            timer.invalidate()
            self.hoverTimer = None
        self.setNeedsDisplay_(True)
        self.target().positionStartHint()

    def highlight_(self, pressed):
        super().highlight_(pressed)
        if pressed:
            self.depth = 16
        elif getattr(self, 'bounceTimer', None) is None:
            self.depth = 0
        self.setNeedsDisplay_(True)
        self.target().positionStartHint()

    @objc.python_method
    def bounce(self):
        if getattr(self, 'bounceTimer', None) is not None:
            self.bounceTimer.invalidate()
        self.bounceStart = time.monotonic()
        self.depth = 16
        self.setNeedsDisplay_(True)
        self.bounceTimer = F.NSTimer.timerWithTimeInterval_target_selector_userInfo_repeats_(
            1 / 40, self, 'advanceBounce:', None, True)
        F.NSRunLoop.mainRunLoop().addTimer_forMode_(self.bounceTimer, F.NSRunLoopCommonModes)

    def advanceBounce_(self, timer):
        t = min(1, (time.monotonic() - self.bounceStart) / .34)
        self.depth = 16 * (1 - t) ** 2 * abs(math.cos(t * 1.5 * math.pi))
        if t >= 1:
            timer.invalidate()
            self.bounceTimer = None
        self.setNeedsDisplay_(True)
        self.target().positionStartHint()

    def acceptsFirstMouse_(self, event):
        return True


# Each clock pixel has a clockwise angle measured from 12 o'clock.
# Sorting lets the countdown paint only the pixels inside the remaining slice.
DIAL_PIXELS = sorted(
    (math.atan2(x, -y) / math.tau % 1, 190 + x, 282 + y)
    for y in range(-84, 85, 4)
    for x in range(-84, 85, 4)
    if x*x + y*y <= 84*84
)
DIAL_DOTS = [
    (round(192 + 79 * math.sin(i * math.tau / 40)) - 1,
     round(284 - 79 * math.cos(i * math.tau / 40)) - 1)
    for i in range(40)
]


class StartHintView(A.NSView):
    def isFlipped(self):
        return True

    def drawRect_(self, dirty):
        A.NSColor.clearColor().set()
        A.NSRectFillUsingOperation(self.bounds(), A.NSCompositingOperationCopy)
        direction = getattr(self, 'arrowDirection', 'down')
        offset = getattr(self, 'arrowOffset', 0)
        width = self.bounds().size.width
        title_x, title_y = width / 2, 4
        if direction == 'down':
            arrow_x, arrow_y = getattr(self, 'arrowX', title_x), 24 + offset
            title_y += offset
        elif direction == 'right':
            arrow_x, arrow_y, title_x = width - 11 + offset, 16, title_x - 7 + offset
        else:
            arrow_x, arrow_y, title_x = 11 - offset, 16, title_x + 7 - offset

        for shadow, fill in ((1, INK), (0, CREAM)):
            label = F.NSAttributedString.alloc().initWithString_attributes_(
                'CLICK TO START', {A.NSFontAttributeName: game_font(19),
                                   A.NSForegroundColorAttributeName: color(fill)})
            label.drawAtPoint_((round(title_x - label.size().width / 2), title_y + shadow))

        # The outline keeps the small sprite readable over light and dark desktops.
        arrow = ('...#####...', '...#ggg#...', '...#ggg#...', '####ggg####',
                 '.#ggggggg#.', '..#ggggg#..', '...#ggg#...', '....#g#....', '.....#.....')
        for row, line in enumerate(arrow):
            for col, pixel in enumerate(line):
                if pixel == '.':
                    continue
                x, y = col - 5, row - 4
                if direction == 'right':
                    x, y = y, -x
                elif direction == 'left':
                    x, y = -y, x
                # Snap both tile edges to the logical grid at 125% scale.
                left, top = round(arrow_x + x * 1.25), round(arrow_y + y * 1.25)
                right, bottom = round(arrow_x + (x + 1) * 1.25), round(arrow_y + (y + 1) * 1.25)
                rect(left, top, right - left, bottom - top, INK if pixel == '#' else GOLD)


class PetView(A.NSView):
    def isFlipped(self):
        return True

    def updateTrackingAreas(self):
        super().updateTrackingAreas()
        previous = getattr(self, 'hoverTrackingArea', None)
        if previous is not None:
            self.removeTrackingArea_(previous)
        options = (A.NSTrackingMouseEnteredAndExited | A.NSTrackingMouseMoved |
                   A.NSTrackingActiveAlways | A.NSTrackingInVisibleRect)
        self.hoverTrackingArea = A.NSTrackingArea.alloc().initWithRect_options_owner_userInfo_(
            A.NSZeroRect, options, self, None)
        self.addTrackingArea_(self.hoverTrackingArea)

    def mouseEntered_(self, event):
        self.mouseMoved_(event)

    def mouseExited_(self, event):
        self.setHoverTarget_(None)

    def mouseMoved_(self, event):
        if not hasattr(self.controller, 'resetButton'):
            return
        point = self.convertPoint_fromView_(event.locationInWindow(), None)
        d = self.controller
        target = next((control for control in (d.stem, d.resetButton, d.task, d.timeField)
                       if not control.isHidden() and A.NSPointInRect(point, control.frame())
                       and (control not in (d.task, d.timeField) or control.isEditable())), None)
        self.setHoverTarget_(target)

    def setHoverTarget_(self, target):
        previous = getattr(self, 'hoverTarget', None)
        if previous == target:
            return
        for control, hovering in ((previous, False), (target, True)):
            if control == self.controller.stem:
                control.setHovering_(hovering)
            elif control is not None:
                control.hovered = hovering
                control.setNeedsDisplay_(True)
        self.hoverTarget = target
        self.setNeedsDisplay_(True)

    def drawRect_(self, dirty):
        try:
            self.paintSprite()
        except Exception:
            logging.exception('Pet drawing failed')

    @objc.python_method
    def paintSprite(self):
        A.NSGraphicsContext.currentContext().setShouldAntialias_(False)
        color('#000000').colorWithAlphaComponent_(0).set()
        A.NSRectFillUsingOperation(self.bounds(), A.NSCompositingOperationCopy)
        if not hasattr(self, '_sprite'):
            image = A.NSImage.alloc().initWithSize_((WIDTH, HEIGHT))
            image.lockFocusFlipped_(True)
            try:
                A.NSGraphicsContext.currentContext().setShouldAntialias_(False)
                self.paintBase()
            finally:
                image.unlockFocus()
            self._sprite = image
        A.NSGraphicsContext.currentContext().setImageInterpolation_(A.NSImageInterpolationNone)
        self._sprite.drawInRect_fromRect_operation_fraction_respectFlipped_hints_(
            ((0, 0), (WIDTH, HEIGHT)), A.NSZeroRect,
            A.NSCompositingOperationSourceOver, 1, True, None)
        self.paintFace()
        if self.controller.done:
            self.paintConfetti()
        fraction = self.remainingFraction()
        if fraction > 0:
            color('#a55b35').set()
            for angle, x, y in DIAL_PIXELS:
                if angle >= fraction:
                    break
                A.NSRectFill(((x, y), (4, 4)))
        color('#f9e7bb').set()
        for x, y in DIAL_DOTS:
            A.NSRectFill(((x, y), (3, 3)))

        hovered = getattr(self, 'hoverTarget', None)
        if hovered in (self.controller.task, self.controller.timeField) and hovered.isEditable():
            frame = hovered.frame()
            center = frame.origin.x + frame.size.width / 2
            rect(center - 17, frame.origin.y + frame.size.height - 2, 34, 2, '#dda363')

    @objc.python_method
    def remainingFraction(self):
        preview = getattr(self, 'dialMinutes', None)
        if preview is not None:
            seconds = preview * 60
        elif self.controller.done:
            seconds = 0
        else:
            seconds = self.controller.engine.remaining()
        # The face has a fixed 60-minute scale, independent of session length.
        return min(1, seconds / 3600)

    @objc.python_method
    def paintBase(self):
        # Stepped scanlines leave the top dimple and gently flattened base visible.
        shoulders = [(116, 72, 52, 8), (216, 72, 44, 8)]
        for x, y, w, h in shoulders:
            rect(x, y, w, h, INK)
        # Left/right edges of each horizontal band, in the sprite's coordinate space.
        bands = [
            (80, 96, 288), (88, 76, 308), (100, 60, 324),
            (116, 44, 340), (136, 32, 352), (156, 24, 360),
            (180, 16, 368), (212, 12, 372), (272, 16, 368),
            (304, 24, 360), (332, 40, 344), (352, 56, 328),
            (368, 76, 308), (380, 100, 284), (388, 128, 256),
        ]
        bottom = 396
        for i, (y, left, right) in enumerate(bands):
            end = bands[i + 1][0] if i + 1 < len(bands) else bottom
            rect(left, y, right-left, end-y, INK)
        for i, (y, left, right) in enumerate(bands):
            end = bands[i + 1][0] if i + 1 < len(bands) else bottom
            for row in range(y + 4, min(end + 4, bottom - 8), 4):
                # Bridge adjacent bands at their narrowest common width.
                near = bands[min(i+1, len(bands)-1)] if row >= end-4 else bands[i]
                x1, x2 = max(left, near[1])+8, min(right, near[2])-8
                rect(x1, row, x2-x1, 4, '#f45043')
                if row > 268:
                    edge = min(20, 4 + (row-268)//20*4)
                    rect(x2-edge, row, edge, 4, '#d64140')
                if row > 368:
                    rect(x1, row, x2-x1, 4, '#d64140')
        rect(106, 102, 28, 8, '#ff9d78')
        rect(94, 110, 20, 8, '#ff9d78')
        rect(70, 152, 8, 8, '#ff8864')
        rect(298, 194, 8, 8, '#d94139')
        rect(80, 298, 6, 6, '#ff8a62')
        # Concentric pixel discs form the inset timer.
        for y in range(-96, 97, 4):
            for x in range(-96, 97, 4):
                radius = math.hypot(x, y)
                if radius > 96:
                    continue
                shade = INK if radius > 92 else '#ae6543' if radius > 88 else '#c17a4c' if radius > 84 else '#513025'
                rect(192 + x - 2, 284 + y - 2, 4, 4, shade)

    @objc.python_method
    def paintFace(self):
        if not self.controller.done:
            # Face: reflected light in the eyes, square blush, small smile.
            for x in (128, 225):
                rect(x, 121, 30, 32, INK)
                rect(x+4, 125, 9, 9, '#fff7cf')
                rect(x+20, 145, 6, 4, '#542638')
            rect(109, 149, 18, 12, '#ff93a0')
            rect(257, 149, 18, 12, '#ff93a0')
            rect(182, 153, 4, 5, INK)
            rect(186, 158, 12, 4, INK)
            rect(198, 153, 4, 5, INK)
            return
        for eye in (128, 225):
            for x, y in [(0, 12), (7, 5), (14, 0), (21, 5)]:
                rect(eye + x, 128 + y, 8, 8, INK)
        rect(105, 150, 18, 12, '#ff93a0')
        rect(261, 150, 18, 12, '#ff93a0')
        rect(170, 146, 44, 12, INK)
        rect(177, 158, 30, 9, INK)
        rect(184, 161, 16, 6, '#ff93a0')

    @objc.python_method
    def paintConfetti(self):
        start = getattr(self.controller, 'confettiStart', None)
        if start is None:
            return
        rng = random.Random(18)
        elapsed = time.monotonic() - start
        shades = ('#ffda69', '#ff92a8', '#a9da65', '#80dacf', '#c3a6ff')
        for index in range(160):
            side = -1 if index % 2 else 1
            age = elapsed - (index // 32) * .9 - rng.uniform(0, .38)
            x = (192 + side * rng.uniform(28, 122)
                 + side * rng.uniform(16, 76) * age)
            y = 100 + rng.uniform(-18, 28) - rng.uniform(42, 135) * age + 32 * age * age
            if 0 <= age < 1.85 and 4 < x < WIDTH-9 and 4 < y < 204:
                size = (3, 4, 6, 5)[index % 4]
                rect(round(x/2)*2, round(y/2)*2, size, size+2, shades[index % len(shades)])

    def mouseDown_(self, event):
        point = self.convertPoint_fromView_(event.locationInWindow(), None)
        radius = math.hypot(point.x - 192, point.y - 284)
        if 77 <= radius <= 101 and not self.controller.engine.active:
            if not self.window().makeFirstResponder_(self):
                return
            self.controller.done = False
            self.lastAngle = self.dialAngle(point)
            self.dialValue = self.lastAngle or 60
            self.dialMinutes = max(1, round(self.dialValue))
            self.controller.timeField.setObjectValue_(self.dialMinutes * 60)
            self.setNeedsDisplay_(True)
        else:
            self.window().performWindowDragWithEvent_(event)

    @objc.python_method
    def dialAngle(self, point):
        return math.atan2(point.x - 192, 284 - point.y) * 30 / math.pi % 60

    def mouseDragged_(self, event):
        if getattr(self, 'dialMinutes', None) is None:
            return
        p = self.convertPoint_fromView_(event.locationInWindow(), None)
        if math.hypot(p.x - 192, p.y - 284) < 15:
            return
        angle = self.dialAngle(p)
        self.dialValue = min(180, max(0, self.dialValue + (angle - self.lastAngle + 30) % 60 - 30))
        self.lastAngle = angle
        minutes = max(1, round(self.dialValue))
        if minutes != self.dialMinutes:
            self.controller.playDialTick()
        self.dialMinutes = minutes
        self.controller.timeField.setObjectValue_(self.dialMinutes * 60)
        self.setNeedsDisplay_(True)

    def mouseUp_(self, event):
        if getattr(self, 'dialMinutes', None) is None:
            return
        minutes, self.dialMinutes = self.dialMinutes, None
        self.controller.applyMinutes_(minutes)
        self.setNeedsDisplay_(True)


class Controller(A.NSObject):
    def applicationDidFinishLaunching_(self, notification):
        register_font()
        self.done = False
        self.last_checkpoint = 0
        self.last_retry = 0
        self.last_lid_check = 0
        self.error = None
        self.activity = None
        self.lastClick = -math.inf
        self.lastDialTick = -math.inf
        assets = Path(__file__).resolve().parent / 'assets'
        self.clickSound = loadSound(assets / 'ui-click.wav')
        self.dialSound = loadSound(assets / 'dial-notch.wav')
        self.engine = Engine(SUPPORT, Path(os.environ.get('POMODORO_DESTINATION', DEFAULT_DESTINATION)))
        self.sizePreferences = self.preferences()
        saved_size = self.sizePreferences.objectForKey_(SIZE_KEY)
        self.petSizePercent = min(MAX_SIZE, max(MIN_SIZE, int(saved_size))) if saved_size is not None else 100
        size = self.petDimensions()
        self.panel = PetPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            ((0, 0), size), A.NSWindowStyleMaskBorderless, A.NSBackingStoreBuffered, False)
        self.panel.setDelegate_(self)
        self.panel.setTitle_('Pomodoro Pet')
        self.panel.setLevel_(A.NSFloatingWindowLevel)
        self.panel.setOpaque_(False)
        self.panel.setBackgroundColor_(A.NSColor.clearColor())
        self.panel.setHasShadow_(False)
        self.panel.setHidesOnDeactivate_(False)
        self.panel.setReleasedWhenClosed_(False)
        self.panel.setCollectionBehavior_(A.NSWindowCollectionBehaviorCanJoinAllSpaces |
                                          A.NSWindowCollectionBehaviorFullScreenAuxiliary)
        self.view = PetView.alloc().initWithFrame_(((0, 0), size))
        self.view.controller = self
        self.view.setAutoresizesSubviews_(False)
        self.panel.setContentView_(self.view)
        self.view.setBoundsSize_((WIDTH, HEIGHT + STEM_HEADROOM))
        self.view.setBoundsOrigin_((0, -STEM_HEADROOM))
        self.task = CenteredField.alloc().initWithFrame_(((117, 244), (150, 34)))
        self.configureField_(self.task)
        self.task.setStringValue_(self.engine.settings['task'])
        # AppKit's field editor draws its own placeholder at a different baseline.
        self.task.restingPlaceholder = 'Task'
        self.task.cell().setUsesSingleLineMode_(True)
        self.task.cell().setLineBreakMode_(A.NSLineBreakByTruncatingTail)
        self.task.setFont_(game_font(35))
        self.task.restingOffset = -2
        self.task.setAlignment_(A.NSTextAlignmentCenter)
        self.task.setAccessibilityLabel_('Task')
        self.task.setTextColor_(color(GOLD))
        self.timeField = CenteredField.alloc().initWithFrame_(((119, 279), (146, 52)))
        self.configureField_(self.timeField)
        self.timeField.cell().setUsesSingleLineMode_(True)
        self.timeField.setFormatter_(MinutesFormatter.alloc().init())
        self.timeField.setFont_(game_font(51))
        self.timeField.restingOffset = -2
        self.timeField.setAlignment_(A.NSTextAlignmentCenter)
        self.timeField.setTextColor_(color('#fff1ca'))
        self.timeField.setAccessibilityLabel_('Duration')
        self.timeField.setToolTip_('Click a digit to edit minutes and seconds')
        self.stem = StemControl.alloc().initWithFrame_(((116, -STEM_HEADROOM), (160, 92 + STEM_HEADROOM)))
        self.stem.setBordered_(False)
        self.stem.setFocusRingType_(A.NSFocusRingTypeNone)
        self.stem.setTitle_('')
        self.stem.setTarget_(self)
        self.stem.setAction_('toggleSession:')
        self.view.addSubview_(self.stem)
        self.tip = self.makeLabel_frame_('', ((123, 333), (138, 23)))
        self.tip.setFont_(A.NSFont.boldSystemFontOfSize_(12))
        self.completionLabel = self.makeLabel_frame_("Time's up!", ((123, 320), (138, 25)))
        self.completionLabel.setFont_(game_font(22))
        self.completionLabel.setTextColor_(color('#c5eb8a'))
        self.resetButton = ResetControl.alloc().initWithFrame_(((175, 336), (34, 34)))
        self.resetButton.setBordered_(False)
        self.resetButton.setFocusRingType_(A.NSFocusRingTypeNone)
        self.resetButton.setTitle_('')
        self.resetButton.setAccessibilityLabel_('Reset timer')
        self.resetButton.setToolTip_('Reset to the previously set duration')
        self.resetButton.setTarget_(self)
        self.resetButton.setAction_('resetSession:')
        self.view.addSubview_(self.resetButton)
        self.makeMenu()
        pet_menu = self.menu.copy()
        pet_menu.setDelegate_(self)
        self.view.setMenu_(pet_menu)
        self.view.setToolTip_('Drag the dial to set minutes. Drag the tomato to move it. Right-click for options.')
        center = A.NSScreen.mainScreen().visibleFrame()
        self.panel.setFrameOrigin_((center.origin.x + center.size.width - size[0] - 35,
                                   center.origin.y + (center.size.height - size[1]) / 2))
        self.showPet_(None)
        self.panel.makeFirstResponder_(self.view)
        self.timer = F.NSTimer.timerWithTimeInterval_target_selector_userInfo_repeats_(
            0.25, self, 'tick:', None, True)
        F.NSRunLoop.mainRunLoop().addTimer_forMode_(self.timer, F.NSRunLoopCommonModes)
        self.workspaceCenter = A.NSWorkspace.sharedWorkspace().notificationCenter()
        self.workspaceCenter.addObserver_selector_name_object_(self, 'willSleep:', A.NSWorkspaceWillSleepNotification, None)
        self.workspaceCenter.addObserver_selector_name_object_(self, 'willPowerOff:', A.NSWorkspaceWillPowerOffNotification, None)
        self.workspaceCenter.addObserver_selector_name_object_(self, 'didWake:', A.NSWorkspaceDidWakeNotification, None)
        self.flushOutbox()
        self.refresh()
        logging.info('Application ready; bundle=%s menu_item=%s recovered=%s',
                     F.NSBundle.mainBundle().bundleIdentifier(), self.status.isVisible(), self.engine.recovered)

    def windowWillReturnFieldEditor_toObject_(self, window, control):
        if control != getattr(self, 'timeField', None):
            return None
        if not hasattr(self, 'durationEditor'):
            self.durationEditor = DurationEditor.alloc().init()
            self.durationEditor.setFieldEditor_(True)
            self.durationEditor.setRichText_(False)
        return self.durationEditor

    def configureField_(self, field):
        field.setBezeled_(False)
        field.setBordered_(False)
        field.setDrawsBackground_(False)
        field.setTextColor_(color(CREAM))
        field.setFocusRingType_(A.NSFocusRingTypeNone)
        field.setDelegate_(self)
        self.view.addSubview_(field)

    def makeLabel_frame_(self, value, frame):
        label = A.NSTextField.labelWithString_(value)
        label.setFrame_(frame)
        label.setAlignment_(A.NSTextAlignmentCenter)
        label.setTextColor_(color(CREAM))
        self.view.addSubview_(label)
        return label

    def makeMenu(self):
        self.status = A.NSStatusBar.systemStatusBar().statusItemWithLength_(A.NSSquareStatusItemLength)
        self.status.setAutosaveName_('PomodoroPet')
        self.statusImage = tomato_menu_icon()
        self.status.button().setImage_(self.statusImage)
        self.status.button().setImagePosition_(A.NSImageOnly)
        self.status.button().setAccessibilityLabel_('Pomodoro Pet')
        self.menu = A.NSMenu.alloc().init()
        self.menu.setDelegate_(self)
        for title, action in [('Show Pet', 'showPet:'), ('Hide Pet', 'hidePet:'),
                              ('Start / End Early', 'toggleSession:'),
                              ('Set Duration…', 'editDuration:'),
                              ('Settings…', 'showSettings:'),
                              ('Test Sound and Trackpad', 'testFeedback:'),
                              ('Open Log Folder', 'openLogs:'),
                              ('Retry Pending Logs', 'retryLogs:'),
                              ('Quit Pomodoro Pet', 'quitApp:')]:
            item = A.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, 'performMenuAction:', '')
            item.setRepresentedObject_(action)
            item.setTarget_(self)
            self.menu.addItem_(item)
        self.status.setMenu_(self.menu)
        self.status.setVisible_(True)

    @objc.python_method
    def preferences(self):
        return F.NSUserDefaults.standardUserDefaults()

    @objc.python_method
    def petDimensions(self):
        scale = PET_SCALE * self.petSizePercent / 100
        return round(WIDTH * scale), round((HEIGHT + STEM_HEADROOM) * scale)

    def showSettings_(self, sender):
        if not hasattr(self, 'settingsPanel'):
            panel = A.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
                ((0, 0), (300, 112)), A.NSWindowStyleMaskTitled | A.NSWindowStyleMaskClosable |
                A.NSWindowStyleMaskUtilityWindow, A.NSBackingStoreBuffered, False)
            panel.setTitle_('Pomodoro Pet Settings')
            panel.setReleasedWhenClosed_(False)
            panel.setHidesOnDeactivate_(True)
            content = panel.contentView()

            title = A.NSTextField.labelWithString_('Pet Size')
            title.setFont_(A.NSFont.boldSystemFontOfSize_(13))
            title.setFrame_(((18, 74), (192, 19)))
            content.addSubview_(title)

            self.sizeReadout = A.NSTextField.labelWithString_('')
            self.sizeReadout.setAlignment_(A.NSTextAlignmentRight)
            self.sizeReadout.setFrame_(((220, 74), (62, 19)))
            content.addSubview_(self.sizeReadout)

            self.sizeSlider = A.NSSlider.alloc().initWithFrame_(((16, 43), (268, 23)))
            self.sizeSlider.setMinValue_(MIN_SIZE)
            self.sizeSlider.setMaxValue_(MAX_SIZE)
            self.sizeSlider.setContinuous_(True)
            self.sizeSlider.setAccessibilityLabel_('Pet size')
            self.sizeSlider.setTarget_(self)
            self.sizeSlider.setAction_('changePetSize:')
            content.addSubview_(self.sizeSlider)

            reset = A.NSButton.buttonWithTitle_target_action_('Restore 100%', self, 'restorePetSize:')
            reset.setFrame_(((15, 10), (112, 24)))
            content.addSubview_(reset)
            self.settingsPanel = panel
            screen = (self.panel.screen() or A.NSScreen.mainScreen()).visibleFrame()
            panel.setFrameOrigin_((screen.origin.x + screen.size.width - 322,
                                   screen.origin.y + screen.size.height - 168))

        self.updateSizeControls()
        A.NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
        self.settingsPanel.makeKeyAndOrderFront_(None)

    @objc.python_method
    def updateSizeControls(self):
        self.sizeSlider.setIntegerValue_(self.petSizePercent)
        self.sizeReadout.setStringValue_(f'{self.petSizePercent}%')
        self.sizeSlider.setAccessibilityValueDescription_(f'{self.petSizePercent} percent')

    def changePetSize_(self, slider):
        self.setPetSizePercent_(slider.integerValue())

    def restorePetSize_(self, sender):
        self.playClick()
        self.setPetSizePercent_(100)

    def setPetSizePercent_(self, percentage):
        percentage = min(MAX_SIZE, max(MIN_SIZE, percentage))
        if percentage == self.petSizePercent:
            return
        # Preserve the pet's top-right anchor and keep the resized window on screen.
        old_frame = self.panel.frame()
        anchor = old_frame.origin
        if getattr(self, 'shakeTimer', None) is not None:
            self.shakeTimer.invalidate()
            self.shakeTimer = None
            anchor = self.shakeOrigin
        screen = (self.panel.screen() or A.NSScreen.mainScreen()).visibleFrame()
        self.petSizePercent = percentage
        width, height = self.petDimensions()
        x = max(screen.origin.x, min(anchor.x + old_frame.size.width - width,
                                     screen.origin.x + screen.size.width - width))
        y = max(screen.origin.y, min(anchor.y + old_frame.size.height - height,
                                     screen.origin.y + screen.size.height - height))
        self.panel.setContentSize_((width, height))
        self.view.setBoundsSize_((WIDTH, HEIGHT + STEM_HEADROOM))
        self.view.setBoundsOrigin_((0, -STEM_HEADROOM))
        self.panel.setFrameOrigin_((x, y))
        self.positionStartHint()
        self.view.setNeedsDisplay_(True)
        self.sizePreferences.setInteger_forKey_(percentage, SIZE_KEY)
        if hasattr(self, 'settingsPanel'):
            self.updateSizeControls()

    @objc.python_method
    def playClick(self):
        sound = self.clickSound
        now = time.monotonic()
        if sound is not None and now - self.lastClick >= 0.11 and not sound.isPlaying():
            if sound.play():
                self.lastClick = now

    @objc.python_method
    def playDialTick(self):
        sound = self.dialSound
        now = time.monotonic()
        if sound is not None and now - self.lastDialTick >= 0.22 and not sound.isPlaying():
            if sound.play():
                self.lastDialTick = now

    def menuWillOpen_(self, menu):
        self.playClick()

    def performMenuAction_(self, item):
        self.playClick()
        selector = item.representedObject().replace(':', '_')
        getattr(self, selector)(item)

    def controlTextDidEndEditing_(self, notification):
        if not self.engine.active:
            try:
                if notification.object() == self.timeField:
                    seconds = float(self.timeField.objectValue())
                    if seconds > 0:
                        self.applyMinutes_(seconds / 60)
                else:
                    self.saveInputs()
            except (OSError, ValueError) as exc:
                self.showError_(str(exc))

    def control_didFailToFormatString_errorDescription_(self, control, value, message):
        if control == self.timeField:
            self.error = message or 'Enter 1 to 180 minutes.'
            self.refresh()
        return False

    def saveInputs(self):
        self.engine.configure(self.task.stringValue(), self.engine.settings['minutes'])

    def refresh(self):
        running = bool(self.engine.active)
        token = (running, format_remaining(self.engine.remaining()), self.done,
                 self.error, len(self.engine.state['pending']))
        if getattr(self, '_refreshToken', None) == token:
            return
        self._refreshToken = token
        self.task.setEditable_(not running)
        self.task.setToolTip_(self.task.stringValue() or 'Enter a task before starting')
        self.timeField.setEditable_(not running)
        self.timeField.setSelectable_(not running)
        if running or self.timeField.currentEditor() is None:
            self.timeField.formatter().showingCompletion = self.done
            self.timeField.setObjectValue_(0 if self.done else self.engine.remaining())
        action = 'End Early' if running else 'Start'
        self.stem.setNeedsDisplay_(True)
        self.stem.setAccessibilityLabel_(action)
        self.stem.setToolTip_(f'Click the stem to {action.lower()}')
        self.refreshStatusItem()
        message = 'Logs pending' if self.engine.state['pending'] else self.error or ''
        self.tip.setStringValue_(message)
        self.tip.setTextColor_(color('#ffe0a6'))
        self.tip.setHidden_(not bool(message))
        self.tip.setFrameOrigin_((123, 190 if self.done else 333))
        self.completionLabel.setHidden_(not self.done)
        self.resetButton.setHidden_(not self.done)
        self.showStartHint()
        target = getattr(self.view, 'hoverTarget', None)
        if (running and target in (self.task, self.timeField)) or (
                not self.done and target == self.resetButton):
            self.view.setHoverTarget_(None)
        self.panel.invalidateCursorRectsForView_(self.task)
        self.panel.invalidateCursorRectsForView_(self.timeField)
        self.panel.invalidateCursorRectsForView_(self.resetButton)
        self.view.setNeedsDisplay_(True)

    def tick_(self, timer):
        try:
            request = SUPPORT / 'show-request'
            if request.exists():
                request.unlink()
                self.showPet_(None)
            if self.engine.active:
                if time.monotonic() - self.last_lid_check > 2:
                    self.last_lid_check = time.monotonic()
                    if lid_closed():
                        logging.info('Lid closed')
                        self.finishSession_('interrupted')
                if self.engine.active and self.engine.remaining() <= 0:
                    self.finishSession_('completed')
                    self.showPet_(None)
                    self.panel.makeFirstResponder_(self.view)
                    self.playFeedback()
                elif self.engine.active and time.monotonic() - self.last_checkpoint >= 2:
                    self.engine.checkpoint()
                    self.last_checkpoint = time.monotonic()
            if self.engine.state['pending'] and time.monotonic() - self.last_retry > 10:
                self.flushOutbox()
        except Exception as exc:
            logging.exception('Timer operation failed')
            self.error = str(exc)
        self.refresh()

    def toggleSession_(self, sender):
        if sender is not None and sender == self.stem:
            self.playClick()
            self.stem.bounce()
        try:
            if self.engine.active:
                self.finishSession_('completed' if self.engine.remaining() <= 0 else 'interrupted')
            else:
                if not self.panel.makeFirstResponder_(self.view):
                    return
                self.saveInputs()
                if not self.task.stringValue().strip():
                    self.error = 'Enter a task'
                    self.panel.makeFirstResponder_(self.task)
                    self.refresh()
                    return
                self.engine.start()
                self.hideStartHint()
                self.activity = F.NSProcessInfo.processInfo().beginActivityWithOptions_reason_(
                    F.NSActivityUserInitiatedAllowingIdleSystemSleep, 'Pomodoro focus timer')
                self.stopFeedback()
                self.done, self.error = False, None
                self.last_checkpoint = time.monotonic()
                logging.info('Session started; target_seconds=%s', self.engine.active['target'])
            self.refresh()
        except (OSError, ValueError) as exc:
            self.error = str(exc)
            self.refresh()

    def finishSession_(self, status):
        if self.engine.finish(status):
            if getattr(self, 'activity', None) is not None:
                F.NSProcessInfo.processInfo().endActivity_(self.activity)
                self.activity = None
            self.done = status == 'completed'
            logging.info('Session finished; status=%s', status)
            self.flushOutbox()
        self.refresh()

    def flushOutbox(self):
        self.last_retry = time.monotonic()
        try:
            self.engine.flush()
            self.error = None
        except OSError as exc:
            self.error = 'Log saved locally. Waiting to write to the log folder.'
            logging.warning('Outbox delivery pending: %s', exc)

    def retryLogs_(self, sender):
        self.flushOutbox()
        self.refresh()
        if self.engine.state['pending']:
            self.showError_('Logs are still pending. Check that the log folder exists and is writable. Sessions are saved locally.')

    def editDuration_(self, sender):
        if self.engine.active:
            return
        self.showPet_(None)
        self.timeField.setObjectValue_(self.engine.settings['minutes'] * 60)
        self.timeField.selectText_(None)
        self.view.setNeedsDisplay_(True)

    def applyMinutes_(self, minutes):
        self.engine.configure(self.task.stringValue(), minutes)
        if self.done:
            self.stopFeedback()
        self.done = False
        self.error = None
        self.refresh()

    def refreshStatusItem(self):
        button = self.status.button()
        running = bool(self.engine.active)
        remaining = format_remaining(self.engine.remaining()) if running else ''
        show_countdown = running and not self.panel.isVisible()
        length = A.NSVariableStatusItemLength if show_countdown else A.NSSquareStatusItemLength
        if self.status.length() != length:
            self.status.setLength_(length)
            button.setImagePosition_(A.NSImageLeft if show_countdown else A.NSImageOnly)
        if show_countdown:
            font = A.NSFont.monospacedDigitSystemFontOfSize_weight_(13, A.NSFontWeightRegular)
            button.setAttributedTitle_(F.NSAttributedString.alloc().initWithString_attributes_(
                remaining, {A.NSFontAttributeName: font}))
        else:
            button.setTitle_('')
        label = f'Pomodoro Pet · {remaining}' if running else 'Pomodoro Pet'
        button.setToolTip_(label)
        button.setAccessibilityLabel_(label)

    @objc.python_method
    def showStartHint(self):
        if self.engine.active or self.done or not self.panel.isVisible():
            self.hideStartHint()
            return
        if not hasattr(self, 'startHintPanel'):
            size = (HINT_WIDTH, HINT_HEIGHT)
            hint = A.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
                ((0, 0), size), A.NSWindowStyleMaskBorderless |
                A.NSWindowStyleMaskNonactivatingPanel, A.NSBackingStoreBuffered, False)
            hint.setReleasedWhenClosed_(False)
            hint.setOpaque_(False)
            hint.setBackgroundColor_(A.NSColor.clearColor())
            hint.setIgnoresMouseEvents_(True)
            hint.setHasShadow_(False)
            hint.setAccessibilityLabel_('Click stem to start')
            self.startHintView = StartHintView.alloc().initWithFrame_(((0, 0), size))
            hint.setContentView_(self.startHintView)
            self.startHintPanel = hint
        if self.startHintPanel.parentWindow() == self.panel:
            return
        self.panel.addChildWindow_ordered_(self.startHintPanel, A.NSWindowAbove)
        if not A.NSWorkspace.sharedWorkspace().accessibilityDisplayShouldReduceMotion():
            self.hintMotionStart = time.monotonic()
            self.hintMotionTimer = F.NSTimer.timerWithTimeInterval_target_selector_userInfo_repeats_(
                1 / 24, self, 'animateStartHint:', None, True)
            F.NSRunLoop.mainRunLoop().addTimer_forMode_(self.hintMotionTimer, F.NSRunLoopCommonModes)
        self.positionStartHint()
        self.startHintPanel.orderFrontRegardless()

    @objc.python_method
    def positionStartHint(self):
        hint = getattr(self, 'startHintPanel', None)
        if hint is None or hint.parentWindow() != self.panel:
            return
        frame = self.panel.frame()
        bounds = (self.panel.screen() or A.NSScreen.mainScreen()).visibleFrame()
        stem = self.stem.tipInWindow()
        mid_x = frame.origin.x + stem.x
        tip_y = frame.origin.y + stem.y
        scale = self.petSizePercent / 100
        w, h = round(HINT_WIDTH * scale), round(HINT_HEIGHT * scale)
        if hint.frame().size != (w, h):
            hint.setContentSize_((w, h))
            self.startHintView.setBoundsSize_((HINT_WIDTH, HINT_HEIGHT))
        top = tip_y + scale
        if top + h <= bounds.origin.y + bounds.size.height:
            x = max(bounds.origin.x, min(mid_x - w/2, bounds.origin.x + bounds.size.width - w))
            y = top
            self.startHintView.arrowDirection = 'down'
            self.startHintView.arrowX = (mid_x - x) * HINT_WIDTH / w
        else:
            # Close to the top edge, give the hint room beside the stalk.
            on_left = mid_x - w >= bounds.origin.x
            x = mid_x - w - 8 if on_left else mid_x + 8
            y = min(top - h / 2, bounds.origin.y + bounds.size.height - h)
            self.startHintView.arrowDirection = 'right' if on_left else 'left'
        hint.setFrameOrigin_((x, y))
        self.startHintView.setNeedsDisplay_(True)

    def animateStartHint_(self, timer):
        elapsed = time.monotonic() - self.hintMotionStart
        offset = round(4 * math.sin(math.pi * elapsed / 1.1) ** 2)
        if getattr(self.startHintView, 'arrowOffset', 0) != offset:
            self.startHintView.arrowOffset = offset
            self.startHintView.setNeedsDisplay_(True)

    @objc.python_method
    def hideStartHint(self):
        timer = getattr(self, 'hintMotionTimer', None)
        if timer is not None:
            timer.invalidate()
            self.hintMotionTimer = None
        hint = getattr(self, 'startHintPanel', None)
        if hint is not None:
            self.startHintView.arrowOffset = 0
            if hint.parentWindow() == self.panel:
                self.panel.removeChildWindow_(hint)
            hint.orderOut_(None)

    def windowDidMove_(self, notification):
        if notification.object() == self.panel:
            self.positionStartHint()

    def showPet_(self, sender):
        self.panel.makeKeyAndOrderFront_(None)
        self.panel.orderFrontRegardless()
        self.view.setNeedsDisplay_(True)
        A.NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
        self.refreshStatusItem()
        self.showStartHint()
        logging.info('Pet shown; visible=%s', self.panel.isVisible())

    def hidePet_(self, sender):
        self.hideStartHint()
        self.view.setHoverTarget_(None)
        self.panel.orderOut_(None)
        self.refreshStatusItem()
        logging.info('Pet hidden; visible=%s', self.panel.isVisible())

    def resetSession_(self, sender):
        if not self.done:
            return
        self.playClick()
        self.timeField.abortEditing()
        self.panel.makeFirstResponder_(self.view)
        self.stopFeedback()
        self.done = False
        self.error = None
        self.refresh()

    def stopFeedback(self):
        for attr in ('alarmTimer', 'confettiTimer', 'shakeTimer'):
            timer = getattr(self, attr, None)
            if timer is not None:
                timer.invalidate()
                setattr(self, attr, None)
                if attr == 'shakeTimer':
                    self.panel.setFrameOrigin_(self.shakeOrigin)
        self.confettiStart = None
        sound = getattr(self, 'alarmSound', None)
        if sound is not None and sound.isPlaying():
            sound.stop()

    def playFeedback(self):
        self.stopFeedback()
        self.alarmSound = A.NSSound.soundNamed_('Glass')
        self.alarmBeats = ALARM_BEATS
        if self.done:
            self.confettiStart = time.monotonic()
            self.confettiTimer = F.NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
                1 / 24, self, 'confettiFrame:', None, True)
        self.alarmTimer = F.NSTimer.timerWithTimeInterval_target_selector_userInfo_repeats_(
            0.95, self, 'alarmBeat:', None, True)
        F.NSRunLoop.mainRunLoop().addTimer_forMode_(self.alarmTimer, F.NSRunLoopCommonModes)
        self.alarmBeat_(self.alarmTimer)

    def confettiFrame_(self, timer):
        if time.monotonic() - self.confettiStart >= 6:
            timer.invalidate()
            self.confettiTimer = None
            self.confettiStart = None
        self.view.setNeedsDisplay_(True)

    def alarmBeat_(self, timer):
        self.alarmBeats -= 1
        if self.alarmSound:
            if self.alarmSound.isPlaying():
                self.alarmSound.stop()
            self.alarmSound.play()
        else:
            A.NSBeep()
        if getattr(self, 'shakeTimer', None) is not None:
            self.shakeTimer.invalidate()
            self.panel.setFrameOrigin_(self.shakeOrigin)
        self.shakeOrigin = self.panel.frame().origin
        self.shakeStart = time.monotonic()
        self.shakeTimer = F.NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            1 / 60, self, 'shake:', None, True)
        self.pulse_(None)
        logging.info('Alarm beat %s of %s', ALARM_BEATS - self.alarmBeats, ALARM_BEATS)
        if self.alarmBeats == 0:
            timer.invalidate()
            self.alarmTimer = None

    def shake_(self, timer):
        phase = min(1, (time.monotonic() - self.shakeStart) / 0.65)
        offset = round(10 * (1 - phase) * math.sin(phase * 9 * math.pi))
        self.panel.setFrameOrigin_((self.shakeOrigin.x + offset, self.shakeOrigin.y))
        if phase >= 1:
            timer.invalidate()
            self.shakeTimer = None

    def pulse_(self, timer):
        A.NSHapticFeedbackManager.defaultPerformer().performFeedbackPattern_performanceTime_(
            A.NSHapticFeedbackPatternGeneric, A.NSHapticFeedbackPerformanceTimeNow)

    def testFeedback_(self, sender):
        self.playFeedback()

    def openLogs_(self, sender):
        A.NSWorkspace.sharedWorkspace().openURL_(F.NSURL.fileURLWithPath_(str(self.engine.destination)))

    def willSleep_(self, notification):
        logging.info('Workspace will sleep')
        self.endForSystemEvent()

    def willPowerOff_(self, notification):
        self.endForSystemEvent()

    def didWake_(self, notification):
        self.flushOutbox()
        self.refresh()

    def endForSystemEvent(self):
        try:
            if self.engine.active:
                self.finishSession_('completed' if self.engine.remaining() <= 0 else 'interrupted')
        except OSError:
            logging.exception('Failed to persist session at system event')

    def applicationShouldTerminate_(self, sender):
        try:
            if self.engine.active:
                self.finishSession_('completed' if self.engine.remaining() <= 0 else 'interrupted')
            self.flushOutbox()
        except OSError as exc:
            self.showError_('Could not save the session: ' + str(exc))
            return A.NSTerminateCancel
        return A.NSTerminateNow

    def applicationShouldHandleReopen_hasVisibleWindows_(self, app, visible):
        self.showPet_(None)
        return False

    def applicationShouldTerminateAfterLastWindowClosed_(self, app):
        return False

    def quitApp_(self, sender):
        A.NSApplication.sharedApplication().terminate_(None)

    def showError_(self, message):
        self.showPet_(None)
        alert = A.NSAlert.alloc().init()
        alert.setMessageText_('Pomodoro Pet')
        alert.setInformativeText_(message)
        alert.addButtonWithTitle_('Close')
        alert.runModal()


def main():
    SUPPORT.mkdir(parents=True, exist_ok=True)
    # Prevent two app processes from writing the same active-session journal.
    lock = (SUPPORT / 'app.lock').open('w')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        (SUPPORT / 'show-request').touch()
        return
    logging.basicConfig(filename=SUPPORT / 'app.log', level=logging.INFO,
                        format='%(asctime)s %(levelname)s %(message)s')
    app = A.NSApplication.sharedApplication()
    app.setActivationPolicy_(A.NSApplicationActivationPolicyAccessory)
    delegate = Controller.alloc().init()
    app.setDelegate_(delegate)
    AppHelper.runEventLoop()


if __name__ == '__main__':
    main()
