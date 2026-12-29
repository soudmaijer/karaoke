// The Mac app: starts the karaoke, shows its screen in a window of its own and stops it when the window closes.
import AppKit
import WebKit

let screen = URL(string: "http://127.0.0.1:8765")!
let folder = URL(fileURLWithPath: Bundle.main.object(forInfoDictionaryKey: "KaraokeFolder") as! String)
let log = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Logs/Karaoke.log")
let patience = 10.0  // seconds to stop neatly

final class Karaoke: NSObject, NSApplicationDelegate {
    private let window = NSWindow(
        contentRect: NSRect(x: 0, y: 0, width: 1280, height: 800),
        styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
    private let web = WKWebView()
    private var process: Process?
    private var lifeline: Pipe?  // the karaoke stops when this closes, so also when this app crashes
    private var isShown = false
    private var isQuitting = false

    func applicationDidFinishLaunching(_: Notification) {
        window.title = "Karaoke"
        window.contentView = web
        window.minSize = NSSize(width: 800, height: 500)
        window.collectionBehavior = .fullScreenPrimary
        window.center()
        window.setFrameAutosaveName("karaoke")
        window.makeKeyAndOrderFront(nil)
        window.makeFirstResponder(web)
        NSApp.activate()
        open()
    }

    func applicationShouldTerminateAfterLastWindowClosed(_: NSApplication) -> Bool { true }

    func applicationShouldTerminate(_: NSApplication) -> NSApplication.TerminateReply {
        guard let process, process.isRunning else { return .terminateNow }
        isQuitting = true
        try? lifeline?.fileHandleForWriting.close()
        DispatchQueue.main.asyncAfter(deadline: .now() + patience) { NSApp.reply(toApplicationShouldTerminate: true) }
        return .terminateLater
    }

    @objc func reload() {
        if isShown { web.load(URLRequest(url: screen)) } else if process == nil { open() }
    }

    /// Shows the karaoke when it already runs, from a terminal for example, and starts it otherwise.
    private func open() {
        show(message: "Karaoke start...", details: "De eerste keer duurt dit langer: de app haalt dan alles op wat hij nodig heeft.")
        isAnswering { answering in
            if answering { self.showScreen() } else { self.start() }
        }
    }

    private func start() {
        FileManager.default.createFile(atPath: log.path, contents: nil)
        let process = Process(), lifeline = Pipe()
        process.executableURL = folder.appendingPathComponent("run.sh")
        process.arguments = ["--window"]
        // An app does not get the PATH of the terminal, and uv can be in any of these.
        let home = NSHomeDirectory()
        process.environment = ProcessInfo.processInfo.environment.merging([
            "PATH": "/opt/homebrew/bin:/usr/local/bin:\(home)/.local/bin:\(home)/.cargo/bin:/usr/bin:/bin:/usr/sbin:/sbin",
            "PYTHONUNBUFFERED": "1",
        ]) { $1 }
        process.standardInput = lifeline
        let output = try? FileHandle(forWritingTo: log)
        process.standardOutput = output
        process.standardError = output
        process.terminationHandler = { _ in DispatchQueue.main.async { self.ended() } }
        do { try process.run() } catch {
            show(message: "Karaoke start niet", details: "\(error.localizedDescription)\n\nStaat de map nog op \(folder.path)?")
            return
        }
        (self.process, self.lifeline) = (process, lifeline)
        waitForScreen()
    }

    private func ended() {
        process = nil
        isShown = false
        if isQuitting {
            NSApp.reply(toApplicationShouldTerminate: true)
            return
        }
        let lines = ((try? String(contentsOf: log, encoding: .utf8)) ?? "").split(whereSeparator: \.isNewline).suffix(8)
        show(message: "Karaoke is gestopt", details: "Druk op Cmd+R om opnieuw te starten.\n\n" + lines.joined(separator: "\n"))
    }

    private func waitForScreen() {
        isAnswering { answering in
            if answering { self.showScreen() } else if self.process != nil {
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) { self.waitForScreen() }
            }
        }
    }

    private func isAnswering(_ then: @escaping (Bool) -> Void) {
        let request = URLRequest(url: screen.appendingPathComponent("state"), timeoutInterval: 2)
        URLSession.shared.dataTask(with: request) { _, response, _ in
            DispatchQueue.main.async { then((response as? HTTPURLResponse)?.statusCode == 200) }
        }.resume()
    }

    private func showScreen() {
        isShown = true
        web.load(URLRequest(url: screen))
    }

    private func show(message: String, details: String) {
        func escaped(_ text: String) -> String {
            text.replacingOccurrences(of: "&", with: "&amp;").replacingOccurrences(of: "<", with: "&lt;")
        }
        web.loadHTMLString("""
            <body style="background:#10131c;color:#fff;font:18px 'Avenir Next',sans-serif;display:grid;place-content:center;height:90vh">
            <h1>\(escaped(message))</h1><p style="color:#9aa3b8;white-space:pre-wrap;max-width:80ch">\(escaped(details))</p>
            """, baseURL: nil)
    }
}

func menu(_ title: String, _ items: [NSMenuItem]) -> NSMenuItem {
    let holder = NSMenuItem()
    holder.submenu = NSMenu(title: title)
    items.forEach(holder.submenu!.addItem)
    return holder
}

let app = NSApplication.shared
let karaoke = Karaoke()
app.delegate = karaoke
app.setActivationPolicy(.regular)
let fullScreen = NSMenuItem(title: "Volledig scherm", action: #selector(NSWindow.toggleFullScreen), keyEquivalent: "f")
fullScreen.keyEquivalentModifierMask = [.command, .control]
app.mainMenu = NSMenu()
app.mainMenu!.addItem(menu("Karaoke", [
    NSMenuItem(title: "Verberg Karaoke", action: #selector(NSApplication.hide), keyEquivalent: "h"),
    NSMenuItem(title: "Stop Karaoke", action: #selector(NSApplication.terminate), keyEquivalent: "q"),
]))
app.mainMenu!.addItem(menu("Venster", [
    NSMenuItem(title: "Ververs", action: #selector(Karaoke.reload), keyEquivalent: "r"),
    fullScreen,
    NSMenuItem(title: "Minimaliseer", action: #selector(NSWindow.performMiniaturize), keyEquivalent: "m"),
    NSMenuItem(title: "Sluit", action: #selector(NSWindow.performClose), keyEquivalent: "w"),
]))
app.run()
