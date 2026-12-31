// Captures the audio of one app and writes it to stdout as raw float32 stereo.
// The first line on stderr is the sample rate. The app is muted while this runs.
// Usage: capture <bundle-id-prefix | pid>
import CoreAudio
import Foundation

func fail(_ message: String) -> Never {
    FileHandle.standardError.write(Data("ERROR \(message)\n".utf8))
    exit(1)
}

func check(_ status: OSStatus, _ step: String) {
    if status != noErr { fail("\(step): OSStatus \(status)") }
}

func address(_ selector: AudioObjectPropertySelector) -> AudioObjectPropertyAddress {
    AudioObjectPropertyAddress(
        mSelector: selector, mScope: kAudioObjectPropertyScopeGlobal, mElement: kAudioObjectPropertyElementMain)
}

func audioProcesses() -> [AudioObjectID] {
    var addr = address(kAudioHardwarePropertyProcessObjectList)
    let system = AudioObjectID(kAudioObjectSystemObject)
    var size: UInt32 = 0
    check(AudioObjectGetPropertyDataSize(system, &addr, 0, nil, &size), "process list size")
    var ids = [AudioObjectID](repeating: 0, count: Int(size) / MemoryLayout<AudioObjectID>.size)
    check(AudioObjectGetPropertyData(system, &addr, 0, nil, &size, &ids), "process list")
    return ids
}

func bundleID(_ process: AudioObjectID) -> String {
    var addr = address(kAudioProcessPropertyBundleID)
    var value: Unmanaged<CFString>?
    var size = UInt32(MemoryLayout<Unmanaged<CFString>?>.size)
    guard AudioObjectGetPropertyData(process, &addr, 0, nil, &size, &value) == noErr else { return "" }
    return value.map { $0.takeRetainedValue() as String } ?? ""
}

func pid(_ process: AudioObjectID) -> pid_t {
    var addr = address(kAudioProcessPropertyPID)
    var value: pid_t = -1
    var size = UInt32(MemoryLayout<pid_t>.size)
    _ = AudioObjectGetPropertyData(process, &addr, 0, nil, &size, &value)
    return value
}

guard CommandLine.arguments.count == 2 else { fail("usage: capture <bundle-id-prefix | pid>") }
let target = CommandLine.arguments[1]
func targetProcesses() -> [AudioObjectID] {
    audioProcesses().filter { process in
        if let wanted = pid_t(target) { return pid(process) == wanted }
        return bundleID(process).hasPrefix(target)
    }
}

func defaultOutput() -> AudioObjectID {
    var addr = address(kAudioHardwarePropertyDefaultOutputDevice)
    var value = AudioObjectID(kAudioObjectUnknown)
    var size = UInt32(MemoryLayout<AudioObjectID>.size)
    _ = AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject), &addr, 0, nil, &size, &value)
    return value
}

var output = defaultOutput()

struct Tap {
    let id: AudioObjectID
    let uid: String
    let processes: [AudioObjectID]
}

/// Takes the sound of these processes, and mutes them.
func makeTap(_ processes: [AudioObjectID]) -> Tap {
    let description = CATapDescription(stereoMixdownOfProcesses: processes)
    description.isPrivate = true
    description.muteBehavior = .mutedWhenTapped
    var id = AudioObjectID(kAudioObjectUnknown)
    check(AudioHardwareCreateProcessTap(description, &id), "create tap")
    return Tap(id: id, uid: description.uuid.uuidString, processes: processes)
}

let targets = targetProcesses()
if targets.isEmpty { fail("Wacht op Spotify") }
var taps = [makeTap(targets)]

var format = AudioStreamBasicDescription()
var formatSize = UInt32(MemoryLayout<AudioStreamBasicDescription>.size)
var formatAddress = address(kAudioTapPropertyFormat)
check(AudioObjectGetPropertyData(taps[0].id, &formatAddress, 0, nil, &formatSize, &format), "tap format")

let aggregateDescription: [String: Any] = [
    kAudioAggregateDeviceNameKey: "karaoke-capture",
    kAudioAggregateDeviceUIDKey: UUID().uuidString,
    kAudioAggregateDeviceIsPrivateKey: true,
    kAudioAggregateDeviceTapListKey: [[kAudioSubTapUIDKey: taps[0].uid]],
]
var device = AudioObjectID(kAudioObjectUnknown)
check(AudioHardwareCreateAggregateDevice(aggregateDescription as CFDictionary, &device), "create device")

// macOS divides the level of a tap by the number of stereo pairs of the output device, so undo that.
func stereoPairs(_ device: AudioObjectID) -> Float {
    var addr = AudioObjectPropertyAddress(
        mSelector: kAudioDevicePropertyStreamConfiguration, mScope: kAudioObjectPropertyScopeOutput,
        mElement: kAudioObjectPropertyElementMain)
    var size: UInt32 = 0
    guard AudioObjectGetPropertyDataSize(device, &addr, 0, nil, &size) == noErr, size > 0 else { return 1 }
    let raw = UnsafeMutableRawPointer.allocate(byteCount: Int(size), alignment: MemoryLayout<AudioBufferList>.alignment)
    defer { raw.deallocate() }
    guard AudioObjectGetPropertyData(device, &addr, 0, nil, &size, raw) == noErr else { return 1 }
    let list = UnsafeMutableAudioBufferListPointer(raw.assumingMemoryBound(to: AudioBufferList.self))
    return max(1, Float(list.reduce(0) { $0 + Int($1.mNumberChannels) } / 2))
}
var level = stereoPairs(output)  // changes with the output, on the queue of the capture

let queue = DispatchQueue(label: "capture", qos: .userInteractive)
var ioProc: AudioDeviceIOProcID?
check(AudioDeviceCreateIOProcIDWithBlock(&ioProc, device, queue) { _, input, _, _, _ in
    let buffers = UnsafeMutableAudioBufferListPointer(UnsafeMutablePointer(mutating: input))
    guard let first = buffers.first, first.mNumberChannels == 2 else { return }
    var remaining = Int(first.mDataByteSize)
    var louder = [Float](repeating: 0, count: remaining / MemoryLayout<Float>.size)
    for buffer in buffers where buffer.mDataByteSize == first.mDataByteSize {  // one for each tap
        guard let captured = buffer.mData?.assumingMemoryBound(to: Float.self) else { continue }
        for i in louder.indices { louder[i] += captured[i] * level }
    }
    louder.withUnsafeMutableBytes { bytes in
        var data = bytes.baseAddress!
        while remaining > 0 {
            let written = write(STDOUT_FILENO, data, remaining)
            if written <= 0 {
                DispatchQueue.main.async { stop() }  // the reader is gone
                return
            }
            data += written
            remaining -= written
        }
    }
}, "create io proc")

func stop() -> Never {
    AudioDeviceStop(device, ioProc)
    if let ioProc { AudioDeviceDestroyIOProcID(device, ioProc) }
    AudioHardwareDestroyAggregateDevice(device)
    for tap in taps { AudioHardwareDestroyProcessTap(tap.id) }
    exit(0)
}

// Stop cleanly on Ctrl-C, and when the reader closes the pipe, so the app is unmuted again.
signal(SIGPIPE, SIG_IGN)
let signalSources = [SIGINT, SIGTERM].map { number -> DispatchSourceSignal in
    signal(number, SIG_IGN)
    let source = DispatchSource.makeSignalSource(signal: number, queue: .main)
    source.setEventHandler { stop() }
    source.resume()
    return source
}
/// Spotify starts helpers with sound of their own, often right when the next song begins. The capture goes on and takes them along.
func add(_ new: [AudioObjectID], to current: [AudioObjectID]) {
    let gone = taps.filter { !$0.processes.contains(where: current.contains) }
    taps = taps.filter { $0.processes.contains(where: current.contains) } + [makeTap(new)]
    var addr = address(kAudioAggregateDevicePropertyTapList)
    var list = Unmanaged.passRetained(taps.map(\.uid) as CFArray)
    defer { list.release() }
    check(AudioObjectSetPropertyData(device, &addr, 0, nil, UInt32(MemoryLayout.size(ofValue: list)), &list), "add tap")
    gone.forEach { AudioHardwareDestroyProcessTap($0.id) }
}
let parent = getppid()
let parentCheck = DispatchSource.makeTimerSource(queue: .main)
parentCheck.schedule(deadline: .now() + 1, repeating: 1)
parentCheck.setEventHandler {
    // Stop when nobody listens anymore, and when the app is closed: audio.py then starts a new capture. When the sound goes to
    // another device the capture goes on, so nothing of the song is missed.
    let current = targetProcesses()
    if getppid() != parent || current.isEmpty { stop() }
    let new = current.filter { process in !taps.contains { $0.processes.contains(process) } }
    if !new.isEmpty { add(new, to: current) }
    if defaultOutput() != output {
        output = defaultOutput()
        let pairs = stereoPairs(output)
        queue.async { level = pairs }
    }
}
parentCheck.resume()

FileHandle.standardError.write(Data("\(Int(format.mSampleRate))\n".utf8))
check(AudioDeviceStart(device, ioProc), "start")
dispatchMain()
