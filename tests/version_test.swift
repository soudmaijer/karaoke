import Foundation

@main
struct Test {
    static func main() {
        precondition(Version("0.10.0")! > Version("0.9.9")!)
        precondition(Version("v1.0.0")! == Version("1.0.0")!)
        for wrong in ["", "1", "1.2", "1.2.3.4", "1..3", "1.2.x", "1.2.-3", "latest"] { precondition(Version(wrong) == nil, wrong) }
        let release = "https://github.com/someone/karaoke/releases"
        precondition(Version(ofRelease: URL(string: "\(release)/tag/v0.2.0")!)?.description == "0.2.0")
        precondition(Version(ofRelease: URL(string: release)!) == nil)
    }
}
