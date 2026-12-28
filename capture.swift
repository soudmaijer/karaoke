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
let targets = audioProcesses().filter { process in
    if let wanted = pid_t(target) { return pid(process) == wanted }
    return bundleID(process).hasPrefix(target)
}
if targets.isEmpty { fail("no audio process found for \(target); is the app open and has it played something?") }

let description = CATapDescription(stereoMixdownOfProcesses: targets)
description.isPrivate = true
description.muteBehavior = .mutedWhenTapped

var tap = AudioObjectID(kAudioObjectUnknown)
check(AudioHardwareCreateProcessTap(description, &tap), "create tap")

var format = AudioStreamBasicDescription()
var formatSize = UInt32(MemoryLayout<AudioStreamBasicDescription>.size)
var formatAddress = address(kAudioTapPropertyFormat)
check(AudioObjectGetPropertyData(tap, &formatAddress, 0, nil, &formatSize, &format), "tap format")

let aggregateDescription: [String: Any] = [
    kAudioAggregateDeviceNameKey: "karaoke-capture",
    kAudioAggregateDeviceUIDKey: UUID().uuidString,
    kAudioAggregateDeviceIsPrivateKey: true,
    kAudioAggregateDeviceTapListKey: [[kAudioSubTapUIDKey: description.uuid.uuidString]],
]
var device = AudioObjectID(kAudioObjectUnknown)
check(AudioHardwareCreateAggregateDevice(aggregateDescription as CFDictionary, &device), "create device")

let queue = DispatchQueue(label: "capture", qos: .userInteractive)
var ioProc: AudioDeviceIOProcID?
check(AudioDeviceCreateIOProcIDWithBlock(&ioProc, device, queue) { _, input, _, _, _ in
    let buffers = UnsafeMutableAudioBufferListPointer(UnsafeMutablePointer(mutating: input))
    guard let first = buffers.first, first.mNumberChannels == 2, var data = first.mData else { return }
    var remaining = Int(first.mDataByteSize)
    while remaining > 0 {
        let written = write(STDOUT_FILENO, data, remaining)
        if written <= 0 {
            DispatchQueue.main.async { stop() }  // the reader is gone
            return
        }
        data += written
        remaining -= written
    }
}, "create io proc")

func stop() -> Never {
    AudioDeviceStop(device, ioProc)
    if let ioProc { AudioDeviceDestroyIOProcID(device, ioProc) }
    AudioHardwareDestroyAggregateDevice(device)
    AudioHardwareDestroyProcessTap(tap)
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
let parent = getppid()
let parentCheck = DispatchSource.makeTimerSource(queue: .main)
parentCheck.schedule(deadline: .now() + 1, repeating: 1)
parentCheck.setEventHandler { if getppid() != parent { stop() } }
parentCheck.resume()

FileHandle.standardError.write(Data("\(Int(format.mSampleRate))\n".utf8))
check(AudioDeviceStart(device, ioProc), "start")
dispatchMain()
