import AppKit
import WebKit

final class Controller: NSObject, NSApplicationDelegate, WKUIDelegate, WKNavigationDelegate, WKScriptMessageHandler {
    private let backend = Process()
    private let lifetime = Pipe()
    private let output = Pipe()
    private var window: NSWindow!
    private var page: WKWebView!
    private var port: Int?
    private var stopping = false
    private let check = CommandLine.arguments.contains("--smoke-test")

    func applicationDidFinishLaunching(_ note: Notification) {
        NSApp.appearance = NSAppearance(named: .darkAqua)
        let menu = NSMenu()
        let appMenu = NSMenu()
        let settingsItem = appMenu.addItem(withTitle:"Settings…",action:#selector(openSettings),keyEquivalent:",")
        settingsItem.target = self
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle:"Quit Ensemble Régie",action:#selector(NSApplication.terminate(_:)),keyEquivalent:"q")
        menu.addItem(withTitle:"",action:nil,keyEquivalent:"").submenu = appMenu
        let edit = NSMenu(title:"Edit")
        for (title,action,key) in [("Undo","undo:","z"),("Cut","cut:","x"),("Copy","copy:","c"),("Paste","paste:","v"),("Select All","selectAll:","a")] {
            edit.addItem(withTitle:title,action:Selector(action),keyEquivalent:key)
        }
        menu.addItem(withTitle:"",action:nil,keyEquivalent:"").submenu = edit
        let windows = NSMenu(title:"Window")
        windows.addItem(withTitle:"Minimize",action:#selector(NSWindow.performMiniaturize(_:)),keyEquivalent:"m")
        windows.addItem(withTitle:"Close",action:#selector(NSWindow.performClose(_:)),keyEquivalent:"w")
        menu.addItem(withTitle:"",action:nil,keyEquivalent:"").submenu = windows
        NSApp.mainMenu = menu

        let screen = NSScreen.main?.visibleFrame.size ?? NSSize(width:1280,height:840)
        let size = NSSize(width:min(1360,screen.width-60),height:min(860,screen.height-65))
        window = NSWindow(contentRect:NSRect(origin:.zero,size:size),styleMask:[.titled,.closable,.miniaturizable,.resizable],backing:.buffered,defer:false)
        window.isReleasedWhenClosed = false
        window.title = "Ensemble Régie"
        window.minSize = NSSize(width:960,height:620)
        window.center()
        let config = WKWebViewConfiguration()
        config.userContentController.add(self, name:"selectFolder")
        config.userContentController.add(self, name:"appearance")
        config.websiteDataStore = .nonPersistent()
        page = WKWebView(frame:.zero,configuration:config)
        page.navigationDelegate = self
        page.uiDelegate = self
        window.contentView = page
        if !check {
            window.makeKeyAndOrderFront(nil)
            NSApp.activate(ignoringOtherApps:true)
        }
        guard let base = Bundle.main.resourceURL else { return fail("Missing application resources") }
        let root = FileManager.default.homeDirectoryForCurrentUser
        let env = ProcessInfo.processInfo.environment
        var child = env
        child["PATH"] = root.path + "/.local/bin:/opt/homebrew/bin:/usr/local/bin:" + (env["PATH"] ?? "/usr/bin:/bin")
        child["AI_ROOM_NATIVE"] = "1"
        backend.executableURL = URL(fileURLWithPath:"/usr/bin/python3")
        backend.arguments = ["-B","-E",base.appendingPathComponent("app.py").path,"--no-browser"]
        backend.currentDirectoryURL = base
        backend.environment = child
        backend.standardInput = lifetime
        backend.standardOutput = output
        backend.terminationHandler = { [weak self] _ in
            DispatchQueue.main.async {
                if let self = self, !self.stopping { self.fail("Local service unavailable. Check Python 3 and Command Line Tools.") }
            }
        }
        do { try backend.run() } catch { return fail(error.localizedDescription) }
        DispatchQueue.global().async { [weak self] in
            guard let self = self else { return }
            let data = self.output.fileHandleForReading.availableData
            guard let text = String(data:data,encoding:.utf8),
                  let url = URL(string:text.trimmingCharacters(in:.whitespacesAndNewlines)),
                  url.host == "127.0.0.1", url.scheme == "http", url.port != nil else { return }
            DispatchQueue.main.async {
                self.port = url.port
                self.page.load(URLRequest(url:url))
            }
        }
        DispatchQueue.main.asyncAfter(deadline:.now()+12) { [weak self] in
            if let self = self, self.port == nil || self.check { self.fail("Local service did not respond") }
        }
    }

    func webView(_ view: WKWebView, decidePolicyFor action: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        let url = action.request.url
        decisionHandler(url?.scheme == "http" && url?.host == "127.0.0.1" && url?.port == port ? .allow : .cancel)
    }

    func webView(_ view: WKWebView, didFinish navigation: WKNavigation!) {
        guard check else { return }
        DispatchQueue.main.asyncAfter(deadline:.now()+1.0) {
            view.evaluateJavaScript("document.body.dataset.ready === 'true' && !!document.querySelector('.empty button')") { result, _ in
                guard (result as? Bool) == true else { return self.fail("Dashboard not connected") }
                view.evaluateJavaScript("settings(); applyTheme('american'); applyTheme('french')") { _, _ in
                    DispatchQueue.main.asyncAfter(deadline:.now()+0.35) {
                        guard self.window.appearance?.name == .aqua else {
                            return self.fail("Native theme preview did not update")
                        }
                        print("PASS • native WebKit, authenticated dashboard and theme preview")
                        NSApp.terminate(nil)
                    }
                }
            }
        }
    }

    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        let alert = NSAlert()
        alert.messageText = message
        alert.addButton(withTitle:"Confirm")
        alert.addButton(withTitle:"Cancel")
        alert.beginSheetModal(for:window) { completionHandler($0 == .alertFirstButtonReturn) }
    }

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.frameInfo.isMainFrame, message.frameInfo.request.url?.port == port else { return }
        if message.name == "appearance" {
            let dark = message.body as? String == "dark"
            window.appearance = NSAppearance(named:dark ? .darkAqua : .aqua)
            return
        }
        let picker = NSOpenPanel()
        picker.canChooseDirectories = true
        picker.canChooseFiles = false
        picker.canCreateDirectories = true
        picker.allowsMultipleSelection = false
        picker.beginSheetModal(for:window) { result in
            guard result == .OK, let folder = picker.url?.path else { return }
            self.page.callAsyncJavaScript("window.folderSelected(path)", arguments:["path":folder], in:nil, in:.page)
        }
    }

    @objc func openSettings() {
        page.evaluateJavaScript("if(!document.querySelector('dialog').open) settings()")
    }

    func fail(_ text:String) {
        if check { print(text); exit(2) }
        let alert = NSAlert()
        alert.messageText = text
        alert.runModal()
        NSApp.terminate(nil)
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
    func applicationWillTerminate(_ note:Notification) {
        stopping = true
        lifetime.fileHandleForWriting.closeFile()
        if backend.isRunning { backend.waitUntilExit() }
    }
}

let app = NSApplication.shared
let controller = Controller()
app.setActivationPolicy(.regular)
app.delegate = controller
app.run()
