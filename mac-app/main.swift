// Eilandkapers voor de Mac: start de spelserver en toont het bord in een eigen venster
// op volledig scherm, met een eigen icoon in het Dock en geluid zonder eerst te klikken.
// Bouwen: mac-app/bouw.sh

import Cocoa
import WebKit

let poort = ProcessInfo.processInfo.environment["EK_POORT"] ?? "8739"
let bordURL = URL(string: "http://localhost:\(poort)/tv")!

final class AppDelegate: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate {
    var window: NSWindow!
    var web: WKWebView!
    var server: Process?
    var activiteit: NSObjectProtocol?

    func applicationDidFinishLaunching(_ notification: Notification) {
        maakMenu()
        // Zolang het spel open is, gaat het scherm niet op zwart.
        activiteit = ProcessInfo.processInfo.beginActivity(
            options: [.idleDisplaySleepDisabled, .userInitiated], reason: "Eilandkapers speelt")

        let config = WKWebViewConfiguration()
        config.mediaTypesRequiringUserActionForPlayback = []
        config.preferences.setValue(true, forKey: "fullScreenEnabled")
        web = WKWebView(frame: .zero, configuration: config)
        web.navigationDelegate = self
        web.uiDelegate = self
        web.setValue(false, forKey: "drawsBackground")

        let scherm = NSScreen.main?.frame ?? NSRect(x: 0, y: 0, width: 1600, height: 900)
        window = NSWindow(contentRect: scherm.insetBy(dx: scherm.width * 0.1, dy: scherm.height * 0.1),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        window.title = "Eilandkapers"
        window.backgroundColor = NSColor(red: 0.05, green: 0.31, blue: 0.39, alpha: 1)
        window.collectionBehavior = [.fullScreenPrimary]
        window.contentView = web
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        window.toggleFullScreen(nil)

        laadWachtscherm("Het bord wordt klaargezet…")
        DispatchQueue.global().async {
            let ok = self.zorgVoorServer()
            DispatchQueue.main.async {
                if ok { self.web.load(URLRequest(url: bordURL)) }
                else { self.laadWachtscherm("De server wilde niet starten. Kijk in ~/Library/Logs/Eilandkapers.log wat er misging.") }
            }
        }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    func applicationWillTerminate(_ notification: Notification) {
        if let s = server, s.isRunning { s.terminate(); s.waitUntilExit() }
        if let a = activiteit { ProcessInfo.processInfo.endActivity(a) }
    }

    // MARK: server

    func bereikbaar() -> Bool {
        var req = URLRequest(url: bordURL); req.timeoutInterval = 1
        let klaar = DispatchSemaphore(value: 0); var ok = false
        URLSession.shared.dataTask(with: req) { _, resp, _ in
            ok = (resp as? HTTPURLResponse)?.statusCode == 200; klaar.signal()
        }.resume()
        _ = klaar.wait(timeout: .now() + 2)
        return ok
    }

    func spelMap() -> URL? {
        let naast = Bundle.main.bundleURL.deletingLastPathComponent()
        let vast = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Documents/Wouter/Claude/eilandkapers")
        for m in [naast, vast] where FileManager.default.fileExists(atPath: m.appendingPathComponent("server.py").path) { return m }
        return nil
    }

    func python() -> String? {
        let opties = ["/Library/Frameworks/Python.framework/Versions/Current/bin/python3",
                      "/Library/Frameworks/Python.framework/Versions/3.10/bin/python3",
                      "/opt/homebrew/bin/python3", "/usr/local/bin/python3", "/usr/bin/python3"]
        return opties.first { FileManager.default.isExecutableFile(atPath: $0) }
    }

    func zorgVoorServer() -> Bool {
        if bereikbaar() { return true }   // draait al, bijvoorbeeld in Terminal
        guard let map = spelMap(), let py = python() else { return false }
        let logURL = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Logs/Eilandkapers.log")
        if !FileManager.default.fileExists(atPath: logURL.path) { FileManager.default.createFile(atPath: logURL.path, contents: nil) }
        let log = try? FileHandle(forWritingTo: logURL); log?.seekToEndOfFile()
        log?.write("--- \(Date()) Eilandkapers start ---\n".data(using: .utf8)!)
        let p = Process()
        p.executableURL = URL(fileURLWithPath: py)
        p.arguments = ["-u", "server.py"]
        p.currentDirectoryURL = map
        var env = ProcessInfo.processInfo.environment; env["POORT"] = poort; p.environment = env
        p.standardOutput = log; p.standardError = log
        do { try p.run() } catch { return false }
        server = p
        for _ in 0..<50 { if bereikbaar() { return true }; Thread.sleep(forTimeInterval: 0.2) }
        return false
    }

    // MARK: venster

    func laadWachtscherm(_ tekst: String) {
        web.loadHTMLString("""
        <html><body style="margin:0;height:100vh;display:grid;place-items:center;background:#0d4f63;color:#fff;
        font:600 28px -apple-system,system-ui,sans-serif;text-align:center;padding:40px;box-sizing:border-box">\(tekst)</body></html>
        """, baseURL: nil)
    }

    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) { opnieuwProberen() }
    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) { opnieuwProberen() }
    func opnieuwProberen() {
        laadWachtscherm("Even geduld, ik zoek de server…")
        DispatchQueue.main.asyncAfter(deadline: .now() + 2) { self.web.load(URLRequest(url: bordURL)) }
    }

    @objc func herlaad() { web.load(URLRequest(url: bordURL)) }

    // AirPlay kan een app niet zelf starten; dit opent de beeldscherminstellingen,
    // waar je onder 'Voeg toe' / '+' je Apple TV of AirPlay-tv kiest.
    @objc func airplay() {
        let urls = ["x-apple.systempreferences:com.apple.Displays-Settings.extension",
                    "x-apple.systempreferences:com.apple.preference.displays"]
        for u in urls {
            if let url = URL(string: u), NSWorkspace.shared.open(url) { return }
        }
    }

    // Zet het bord op het andere scherm (bijvoorbeeld de tv via AirPlay) en maak het daar volledig.
    @objc func naarAnderScherm() {
        let schermen = NSScreen.screens
        guard schermen.count > 1 else {
            let a = NSAlert()
            a.messageText = "Er is maar één scherm"
            a.informativeText = "Kies eerst je tv via Beeld > AirPlay naar tv… en zet hem op 'Gebruik als apart beeldscherm'."
            a.runModal()
            return
        }
        let nu = window.screen ?? schermen[0]
        let doel = schermen.first(where: { $0 != nu }) ?? schermen[0]
        let verplaats = {
            self.window.setFrame(doel.visibleFrame, display: true)
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) { self.window.toggleFullScreen(nil) }
        }
        if window.styleMask.contains(.fullScreen) {
            window.toggleFullScreen(nil)
            DispatchQueue.main.asyncAfter(deadline: .now() + 1.0, execute: verplaats)
        } else {
            verplaats()
        }
    }

    func maakMenu() {
        let hoofd = NSMenu()
        let appItem = NSMenuItem(); hoofd.addItem(appItem)
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "Over Eilandkapers", action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "Verberg Eilandkapers", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        appMenu.addItem(withTitle: "Stop Eilandkapers", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appItem.submenu = appMenu
        let beeldItem = NSMenuItem(); hoofd.addItem(beeldItem)
        let beeld = NSMenu(title: "Beeld")
        beeld.addItem(withTitle: "Herlaad het bord", action: #selector(herlaad), keyEquivalent: "r")
        let vol = NSMenuItem(title: "Volledig scherm", action: #selector(NSWindow.toggleFullScreen(_:)), keyEquivalent: "f")
        vol.keyEquivalentModifierMask = [.command, .control]; beeld.addItem(vol)
        beeld.addItem(.separator())
        let ap = NSMenuItem(title: "AirPlay naar tv…", action: #selector(airplay), keyEquivalent: "a")
        ap.keyEquivalentModifierMask = [.command, .shift]; beeld.addItem(ap)
        let ander = NSMenuItem(title: "Zet het bord op het andere scherm", action: #selector(naarAnderScherm), keyEquivalent: "t")
        ander.keyEquivalentModifierMask = [.command, .shift]; beeld.addItem(ander)
        beeldItem.submenu = beeld
        NSApp.mainMenu = hoofd
    }
}

// Netjes afsluiten (en de server stoppen) als macOS of iemand anders de app laat stoppen.
signal(SIGTERM, SIG_IGN)
let stopBron = DispatchSource.makeSignalSource(signal: SIGTERM, queue: .main)
stopBron.setEventHandler { NSApp.terminate(nil) }
stopBron.resume()

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
