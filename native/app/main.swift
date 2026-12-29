import AppKit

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
    NSMenuItem(title: "Over Karaoke", action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: ""),
    NSMenuItem(title: "Zoek naar updates...", action: #selector(Karaoke.lookForUpdate), keyEquivalent: ""),
    NSMenuItem(title: "Wat is er nieuw?", action: #selector(Karaoke.showReleases), keyEquivalent: ""),
    .separator(),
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
