import AVFoundation
let player = try! AVAudioPlayer(contentsOf: URL(fileURLWithPath: CommandLine.arguments[1]))
player.play()
RunLoop.main.run(until: Date() + 25)
