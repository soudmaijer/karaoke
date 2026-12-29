// The Mac app: starts the karaoke, shows its screen in a window of its own and stops it when the window closes.
import AppKit
import WebKit

private let environment = ProcessInfo.processInfo.environment
private let library = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library")
private let screen = URL(string: "http://127.0.0.1:\(environment["KARAOKE_PORT"] ?? "8765")")!
private let log = library.appendingPathComponent("Logs/Karaoke.log")
/// Only in an app made for development: it runs the code in this folder instead of its own.
let developmentFolder = (Bundle.main.object(forInfoDictionaryKey: "KaraokeFolder") as? String).map { URL(fileURLWithPath: $0) }
private let patience = 10.0  // seconds to stop neatly

final class Karaoke: NSObject, NSApplicationDelegate, WKScriptMessageHandler {
    private let window = NSWindow(
        contentRect: NSRect(x: 0, y: 0, width: 1280, height: 800),
        styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
    private let web = WKWebView()
    private var process: Process?
    private var lifeline: Pipe?  // the karaoke stops when this closes, so also when this app crashes
    private var isShown = false
    private var isQuitting = false
    private var opensAgain = false
    private let updater = Updater()

    func applicationDidFinishLaunching(_: Notification) {
        window.title = "Karaoke"
        window.contentView = web
        // The page shows the version and a button to look for updates, which only this app can do.
        let page = web.configuration.userContentController
        page.add(self, name: "update")
        page.addUserScript(WKUserScript(source: "window.karaokeVersion = '\(updater.current)'", injectionTime: .atDocumentStart, forMainFrameOnly: true))
        window.minSize = NSSize(width: 800, height: 500)
        window.collectionBehavior = .fullScreenPrimary
        window.center()
        window.setFrameAutosaveName("karaoke")
        window.makeKeyAndOrderFront(nil)
        window.makeFirstResponder(web)
        NSApp.activate()
        open()
        updater.whenReady = { version in
            // For the page that is open now, and for one that is loaded later.
            let tell = "window.karaokeUpdate = '\(version)'; window.showUpdate?.()"
            page.addUserScript(WKUserScript(source: tell, injectionTime: .atDocumentStart, forMainFrameOnly: true))
            self.web.evaluateJavaScript(tell)
        }
        updater.start()
    }

    func applicationShouldTerminateAfterLastWindowClosed(_: NSApplication) -> Bool { true }

    func applicationShouldTerminate(_: NSApplication) -> NSApplication.TerminateReply {
        guard !isQuitting else { return .terminateLater }
        isQuitting = true
        guard let process, process.isRunning else {
            updater.install()
            openAgainIfAsked()
            return .terminateNow
        }
        try? lifeline?.fileHandleForWriting.close()
        DispatchQueue.main.asyncAfter(deadline: .now() + patience) { NSApp.reply(toApplicationShouldTerminate: true) }
        return .terminateLater
    }

    private func openAgainIfAsked() {
        guard opensAgain else { return }
        _ = try? Process.run(URL(fileURLWithPath: "/bin/sh"), arguments: [
            "-c", "while kill -0 \"$1\" 2>/dev/null; do sleep 0.2; done; open \"$2\"", "sh", "\(getpid())", Bundle.main.bundlePath,
        ])
    }

    @objc func lookForUpdate() {
        guard updater.isPossible else {
            tell("Bijwerken kan hier niet", developmentFolder.map { "Deze app gebruikt de code in \($0.path)." } ?? "Zet Karaoke eerst in de map Programma's.")
            return
        }
        updater.look { result in
            switch result {
            case .failure(let error): self.tell("Zoeken naar updates is mislukt", error.localizedDescription)
            case .success(nil): self.tell("Karaoke is bijgewerkt", "Versie \(self.updater.current) is de nieuwste.")
            case .success(let version?):
                let restart = self.tell("Versie \(version) staat klaar", "De update komt er vanzelf in als je Karaoke sluit. Nu herstarten stopt de muziek.", buttons: ["Bij sluiten", "Herstart nu"])
                if restart == .alertSecondButtonReturn {
                    self.opensAgain = true
                    NSApp.terminate(nil)
                }
            }
        }
    }

    func userContentController(_: WKUserContentController, didReceive message: WKScriptMessage) {
        if message.frameInfo.securityOrigin.host == screen.host() { lookForUpdate() }
    }

    @objc func showReleases() { NSWorkspace.shared.open(updater.releases) }

    @discardableResult
    private func tell(_ message: String, _ details: String, buttons: [String] = ["OK"]) -> NSApplication.ModalResponse {
        let alert = NSAlert()
        alert.messageText = message
        alert.informativeText = details
        buttons.forEach { alert.addButton(withTitle: $0) }
        return alert.runModal()
    }

    @objc func reload() {
        if isShown { web.load(URLRequest(url: screen)) } else if process == nil { open() }
    }

    /// Shows the karaoke when it already runs, from a terminal for example, and starts it otherwise.
    private func open() {
        show(message: "Karaoke start...", details: Self.patienceAsked)
        isAnswering { answering in
            if answering { self.showScreen() } else { self.start() }
        }
    }

    private static let patienceAsked = "De eerste keer duurt dit enkele minuten: de app haalt dan een paar GB op."

    private func start() {
        FileManager.default.createFile(atPath: log.path, contents: nil)
        let process = Process(), lifeline = Pipe()
        if let developmentFolder {
            process.executableURL = developmentFolder.appendingPathComponent("run.sh")
            process.arguments = ["--window"]
            // An app does not get the PATH of the terminal, and uv can be in any of these.
            let home = NSHomeDirectory()
            let path = "/opt/homebrew/bin:/usr/local/bin:\(home)/.local/bin:\(home)/.cargo/bin:/usr/bin:/bin:/usr/sbin:/sbin"
            process.environment = environment.merging(["PATH": path, "PYTHONUNBUFFERED": "1"]) { $1 }
        } else {
            useOwnParts(process)
        }
        process.standardInput = lifeline
        let output = try? FileHandle(forWritingTo: log)
        process.standardOutput = output
        process.standardError = output
        process.terminationHandler = { _ in DispatchQueue.main.async { self.ended() } }
        do { try process.run() } catch {
            show(message: "Karaoke start niet", details: error.localizedDescription)
            return
        }
        (self.process, self.lifeline) = (process, lifeline)
        waitForScreen()
    }

    /// The code and tools are inside the app, which never changes. Everything that is downloaded or learned goes to the Library folder.
    private func useOwnParts(_ process: Process) {
        let code = Bundle.main.resourceURL!.appendingPathComponent("karaoke"), helpers = Bundle.main.bundleURL.appendingPathComponent("Contents/Helpers")
        let data = environment["KARAOKE_DATA"].map { URL(fileURLWithPath: $0) } ?? library.appendingPathComponent("Application Support/Karaoke")
        let caches = library.appendingPathComponent("Caches/Karaoke")
        try? FileManager.default.createDirectory(at: data, withIntermediateDirectories: true)
        process.executableURL = helpers.appendingPathComponent("uv")
        process.arguments = ["run", "--project", code.path, "--frozen", "--no-dev", "python", "-m", "karaoke", "--window"] + CommandLine.arguments.dropFirst()
        process.currentDirectoryURL = code
        process.environment = environment.merging([
            "PATH": "\(helpers.path):/usr/bin:/bin:/usr/sbin:/sbin",
            "KARAOKE_DATA": data.path,
            "KARAOKE_CAPTURE": helpers.appendingPathComponent("capture").path,
            "UV_PROJECT_ENVIRONMENT": data.appendingPathComponent("packages").path,
            "UV_PYTHON_INSTALL_DIR": data.appendingPathComponent("python").path,
            "UV_PYTHON_PREFERENCE": "only-managed",
            "UV_CACHE_DIR": caches.appendingPathComponent("uv").path,
            "UV_NO_CONFIG": "1",
            "PYTHONPYCACHEPREFIX": caches.appendingPathComponent("python").path,
            "PYTHONUNBUFFERED": "1",
            "HF_HUB_DISABLE_TELEMETRY": "1",
        ]) { $1 }
    }

    private func ended() {
        process = nil
        isShown = false
        if isQuitting {
            updater.install()
            openAgainIfAsked()
            NSApp.reply(toApplicationShouldTerminate: true)
            return
        }
        show(message: "Karaoke is gestopt", details: "Druk op Cmd+R om opnieuw te starten.\n\n" + lastMessages(8))
    }

    private func lastMessages(_ count: Int) -> String {
        ((try? String(contentsOf: log, encoding: .utf8)) ?? "").split(whereSeparator: \.isNewline).suffix(count).joined(separator: "\n")
    }

    private func waitForScreen() {
        isAnswering { answering in
            if answering { self.showScreen() } else if self.process != nil {
                self.web.callAsyncJavaScript("document.querySelector('p').textContent = text",
                                             arguments: ["text": Self.patienceAsked + "\n\n" + self.lastMessages(1)], in: nil, in: .page)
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
