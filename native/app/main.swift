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
// Without this menu the keys for copy and paste do nothing in the window.
app.mainMenu!.addItem(menu("Wijzig", [
    NSMenuItem(title: "Knip", action: #selector(NSText.cut), keyEquivalent: "x"),
    NSMenuItem(title: "Kopieer", action: #selector(NSText.copy(_:)), keyEquivalent: "c"),
    NSMenuItem(title: "Plak", action: #selector(NSText.paste), keyEquivalent: "v"),
    NSMenuItem(title: "Selecteer alles", action: #selector(NSText.selectAll), keyEquivalent: "a"),
]))
app.mainMenu!.addItem(menu("Venster", [
    NSMenuItem(title: "Ververs", action: #selector(Karaoke.reload), keyEquivalent: "r"),
    fullScreen,
    NSMenuItem(title: "Minimaliseer", action: #selector(NSWindow.performMiniaturize), keyEquivalent: "m"),
    NSMenuItem(title: "Sluit", action: #selector(NSWindow.performClose), keyEquivalent: "w"),
]))
app.run()
