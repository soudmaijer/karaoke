import Foundation

/// The version of a release, such as 0.1.0 or v0.1.0.
struct Version: Comparable, CustomStringConvertible {
    let numbers: [Int]

    init?(_ text: String) {
        let parts = (text.hasPrefix("v") ? String(text.dropFirst()) : text).split(separator: ".", omittingEmptySubsequences: false)
        let numbers = parts.compactMap { $0.allSatisfy { ("0"..."9").contains($0) } ? Int($0) : nil }
        guard numbers.count == 3, parts.count == 3 else { return nil }
        self.numbers = numbers
    }

    /// GitHub sends releases/latest on to releases/tag/<newest version>.
    init?(ofRelease page: URL) {
        guard page.deletingLastPathComponent().lastPathComponent == "tag" else { return nil }
        self.init(page.lastPathComponent)
    }

    var description: String { numbers.map(String.init).joined(separator: ".") }

    static func < (one: Version, other: Version) -> Bool { one.numbers.lexicographicallyPrecedes(other.numbers) }
}
