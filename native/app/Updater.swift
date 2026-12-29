// Looks for a new release on GitHub, checks its signature and puts it in place when the app closes.
import AppKit
import Security

struct UpdateProblem: LocalizedError {
    let errorDescription: String?
    init(_ description: String) { errorDescription = description }
}

final class Updater: @unchecked Sendable {  // its state is only used on the main thread
    static let interval = 6.0 * 60 * 60

    let releases = URL(string: Bundle.main.object(forInfoDictionaryKey: "KaraokeReleases") as! String)!
    let current = Version(Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as! String)!
    private(set) var ready: (version: Version, app: URL)?  // downloaded and checked
    var whenReady: ((Version) -> Void)?
    private var isLooking = false
    private var timer: Timer?

    func start() {
        guard isPossible else { return }
        let look = { self.look { if case .failure(let error) = $0 { NSLog("Looking for an update failed: \(error.localizedDescription)") } } }
        timer = Timer.scheduledTimer(withTimeInterval: Self.interval, repeats: true) { _ in look() }
        look()
    }

    /// Only for an installed app: not from the disk image, and not for one that runs the code in a folder.
    var isPossible: Bool {
        let place = Bundle.main.bundleURL.deletingLastPathComponent()
        return developmentFolder == nil && place.lastPathComponent == "Applications" && FileManager.default.isWritableFile(atPath: place.path)
    }

    /// Answers with the new version once it is ready to be installed, or nil when there is none.
    func look(then: @escaping (Result<Version?, Error>) -> Void) {
        guard !isLooking else { return then(.failure(UpdateProblem("De app is al aan het zoeken of downloaden."))) }
        isLooking = true
        Task.detached {
            let result: Result<(version: Version, app: URL)?, Error>
            do { result = .success(try await self.fetch()) } catch { result = .failure(error) }
            // Not on the main queue: the answer can show a dialog or quit the app. Both wait for other work on that queue, which would never run.
            RunLoop.main.perform {
                self.isLooking = false
                if case .success(let found?) = result {
                    self.ready = found
                    self.whenReady?(found.version)
                }
                then(result.map { $0?.version })
            }
            CFRunLoopWakeUp(CFRunLoopGetMain())
        }
    }

    /// Puts the new version in the place of this one. The app must be about to quit, with the karaoke already stopped.
    func install() {
        guard let ready else { return }
        do {
            _ = try FileManager.default.replaceItemAt(Bundle.main.bundleURL, withItemAt: ready.app)
            NSLog("Updated to \(ready.version)")
        } catch { NSLog("Update to \(ready.version) failed: \(error)") }
        self.ready = nil
    }

    private func fetch() async throws -> (version: Version, app: URL)? {
        // GitHub repeats its last answer for some minutes, except for an address it has not seen yet.
        let now = URLQueryItem(name: "t", value: "\(Int(Date().timeIntervalSince1970))")
        var request = URLRequest(url: releases.appendingPathComponent("latest").appending(queryItems: [now]), cachePolicy: .reloadIgnoringLocalCacheData)
        request.httpMethod = "HEAD"
        let (_, response) = try await URLSession.shared.data(for: request)
        if response.url?.lastPathComponent == "releases" { return nil }  // there is no release yet
        guard let page = response.url, let latest = Version(ofRelease: page) else { throw UpdateProblem("GitHub gaf geen versie door.") }
        if let ready, ready.version >= latest { return ready }
        guard latest > current else { return nil }

        let image = releases.appendingPathComponent("download/v\(latest)/Karaoke-\(latest).dmg")
        let (download, answer) = try await URLSession.shared.download(from: image)
        guard (answer as? HTTPURLResponse)?.statusCode == 200 else { throw UpdateProblem("Versie \(latest) is niet te downloaden.") }
        let work = FileManager.default.temporaryDirectory.appendingPathComponent("KaraokeUpdate-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: work, withIntermediateDirectories: true)
        let dmg = work.appendingPathComponent("update.dmg"), mount = work.appendingPathComponent("mount"), app = work.appendingPathComponent("Karaoke.app")
        try FileManager.default.moveItem(at: download, to: dmg)
        try run("/usr/bin/hdiutil", "attach", dmg.path, "-nobrowse", "-readonly", "-quiet", "-mountpoint", mount.path)
        defer {
            try? run("/usr/bin/hdiutil", "detach", mount.path, "-force", "-quiet")
            try? FileManager.default.removeItem(at: dmg)
        }
        try run("/usr/bin/ditto", mount.appendingPathComponent("Karaoke.app").path, app.path)
        try checkSignature(of: app)
        let version = NSDictionary(contentsOf: app.appendingPathComponent("Contents/Info.plist"))?["CFBundleShortVersionString"] as? String
        guard version == latest.description else { throw UpdateProblem("De update is versie \(version ?? "?") in plaats van \(latest).") }
        return (latest, app)
    }

    /// The new app must be signed with the same certificate as this one.
    private func checkSignature(of app: URL) throws {
        var running: SecCode?, onDisk: SecStaticCode?, requirement: SecRequirement?, new: SecStaticCode?
        guard SecCodeCopySelf([], &running) == errSecSuccess, let running,
              SecCodeCopyStaticCode(running, [], &onDisk) == errSecSuccess, let onDisk,
              SecCodeCopyDesignatedRequirement(onDisk, [], &requirement) == errSecSuccess, let requirement,
              SecStaticCodeCreateWithPath(app as CFURL, [], &new) == errSecSuccess, let new
        else { throw UpdateProblem("De handtekening van de update is niet te lezen.") }
        let flags = SecCSFlags(rawValue: kSecCSCheckAllArchitectures | kSecCSStrictValidate | kSecCSCheckNestedCode)
        guard SecStaticCodeCheckValidity(new, flags, requirement) == errSecSuccess else {
            throw UpdateProblem("De update is niet ondertekend door de maker van deze app en wordt niet geïnstalleerd.")
        }
    }

    private func run(_ tool: String, _ arguments: String...) throws {
        let process = try Process.run(URL(fileURLWithPath: tool), arguments: arguments)
        process.waitUntilExit()
        guard process.terminationStatus == 0 else { throw UpdateProblem("De update is niet uit te pakken (\(tool) \(process.terminationStatus)).") }
    }
}
