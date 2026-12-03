// PresenceCalendar：替 Presence 读取苹果日历里的课表。
// 日历权限只授予这个 App，所以 Presence 由谁启动（终端、控制面板、tmux）都不影响。
//
// 双击打开：请求日历权限并弹框显示结果（只需一次）。
// Presence 调用（只读，从不请求权限、不弹窗）：
//   open -W -g -j -n PresenceCalendar.app --args --read <日历名> <输出 JSON> <开始秒> <结束秒>

import AppKit
import EventKit

func statusName(_ s: EKAuthorizationStatus) -> String {
    switch s {
    case .notDetermined: return "not_determined"
    case .restricted: return "restricted"
    case .denied: return "denied"
    case .fullAccess: return "full_access"
    case .writeOnly: return "write_only"
    @unknown default: return "unknown"
    }
}

func write(_ obj: [String: Any], to path: String) {
    guard let data = try? JSONSerialization.data(withJSONObject: obj) else { return }
    try? data.write(to: URL(fileURLWithPath: path), options: .atomic)
}

func read(_ args: [String]) -> Int32 {
    guard args.count >= 4, let start = Double(args[2]), let end = Double(args[3]) else {
        FileHandle.standardError.write("用法：--read <日历名> <输出 JSON> <开始秒> <结束秒>\n".data(using: .utf8)!)
        return 2
    }
    let (name, out) = (args[0], args[1])
    let status = EKEventStore.authorizationStatus(for: .event)
    guard status == .fullAccess else {
        write(["ok": false, "status": statusName(status),
               "error": "PresenceCalendar 没有日历的完整访问权限（\(statusName(status))）：在服务器上双击 PresenceCalendar.app 授权"],
              to: out)
        return 1
    }
    let store = EKEventStore()
    let calendars = store.calendars(for: .event).filter { $0.title == name }
    guard !calendars.isEmpty else {
        write(["ok": false, "status": "no_calendar", "error": "找不到名为“\(name)”的日历"], to: out)
        return 1
    }
    let predicate = store.predicateForEvents(
        withStart: Date(timeIntervalSince1970: start), end: Date(timeIntervalSince1970: end), calendars: calendars)
    let events: [[String: Any]] = store.events(matching: predicate).map { ev in
        var d: [String: Any] = [
            // 与原来 Python 版相同的标识，缓存里的课程 ID 保持一致
            "id": ev.calendarItemExternalIdentifier ?? ev.eventIdentifier ?? "",
            "title": ev.title ?? "",
            "start": ev.startDate.timeIntervalSince1970,
            "end": ev.endDate.timeIntervalSince1970,
            "all_day": ev.isAllDay,
        ]
        if let loc = ev.location, !loc.isEmpty { d["location"] = loc }
        return d
    }
    write(["ok": true, "events": events], to: out)
    return 0
}

func grant() -> Never {
    let app = NSApplication.shared
    app.setActivationPolicy(.accessory)
    EKEventStore().requestFullAccessToEvents { granted, _ in
        DispatchQueue.main.async {
            let alert = NSAlert()
            if granted {
                alert.messageText = "已允许读取日历"
                alert.informativeText = "Presence 之后会通过这个 App 读取课表。可以关闭了。"
            } else {
                alert.messageText = "没有获得日历权限"
                alert.informativeText = "请到“系统设置 → 隐私与安全性 → 日历”里打开 PresenceCalendar，再双击一次本 App。"
            }
            NSApp.activate(ignoringOtherApps: true)
            alert.runModal()
            exit(granted ? 0 : 1)
        }
    }
    app.run()
    exit(0)
}

let args = CommandLine.arguments
if let i = args.firstIndex(of: "--read") {
    exit(read(Array(args[(i + 1)...])))
}
grant()
