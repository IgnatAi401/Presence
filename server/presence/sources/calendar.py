"""通过读课表小助手 PresenceCalendar.app（agents/calendar）读取苹果日历中的课程表。

日历权限只授予这个 App，所以 Presence 由谁启动（终端、控制面板、tmux）都能读到。
第一次使用：构建后在服务器上双击 PresenceCalendar.app，在弹窗里允许。这里只读取，从不请求权限。
单独测试：uv run python -m presence.sources.calendar 课程表
"""

from __future__ import annotations

import json
import logging
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from ..engine import Course

log = logging.getLogger(__name__)

DAYS_AHEAD = 14
DAYS_BACK = 1
HELPER_TIMEOUT_SEC = 60
DEFAULT_HELPER = Path(__file__).resolve().parents[3] / "agents" / "calendar" / "build" / "PresenceCalendar.app"


class CalendarUnavailable(RuntimeError):
    pass


def _read_events(helper: Path, calendar_name: str, start: float, end: float) -> list[dict]:
    if not helper.exists():
        raise CalendarUnavailable(f"找不到读课表小助手 {helper}：先运行 agents/calendar/scripts/build-app.sh")
    with tempfile.TemporaryDirectory(prefix="presence-calendar-") as tmp:
        out = Path(tmp) / "events.json"
        # 用 open 启动，系统才把它当作独立 App 检查日历权限；-g -j 在后台、不显示窗口
        cmd = ["/usr/bin/open", "-W", "-g", "-j", "-n", str(helper),
               "--args", "--read", calendar_name, str(out), str(start), str(end)]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=HELPER_TIMEOUT_SEC)
        except subprocess.TimeoutExpired as exc:
            raise CalendarUnavailable("读课表小助手超时没有返回") from exc
        if not out.exists():
            raise CalendarUnavailable(f"读课表小助手没有输出结果：{(r.stderr or r.stdout).strip() or f'退出码 {r.returncode}'}")
        result = json.loads(out.read_text(encoding="utf-8"))
    if not result.get("ok"):
        raise CalendarUnavailable(result.get("error") or "读课表小助手报告失败")
    return result.get("events", [])


def fetch_courses(calendar_name: str, title_strip: str | None = None, now: float | None = None,
                  helper: Path | None = None) -> list[Course]:
    """读取名为 calendar_name 的日历中，过去 1 天到未来 14 天的非全天事件。"""
    now = now or time.time()
    events = _read_events(helper or DEFAULT_HELPER, calendar_name, now - DAYS_BACK * 86400, now + DAYS_AHEAD * 86400)
    strip = re.compile(title_strip) if title_strip else None

    courses = []
    for ev in events:
        if ev.get("all_day"):
            continue
        s, e = float(ev["start"]), float(ev["end"])
        title = str(ev.get("title") or "").strip()
        if strip:
            title = strip.sub("", title).strip() or title
        # 重复事件的每一次共用同一个标识，所以拼上开始时间
        event_id = f"{ev.get('id', '')}@{int(s)}"
        courses.append(Course(event_id, title, s, e, ev.get("location") or None))
    return sorted(courses, key=lambda c: c.start)


if __name__ == "__main__":
    name = sys.argv[1] if len(sys.argv) > 1 else "课程表"
    try:
        for c in fetch_courses(name):
            print(time.strftime("%m-%d %a %H:%M", time.localtime(c.start)),
                  time.strftime("%H:%M", time.localtime(c.end)), c.title, c.location or "")
    except CalendarUnavailable as exc:
        print("读取失败：", exc)
        sys.exit(1)
