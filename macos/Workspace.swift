import AppKit
import WebKit

struct LocalOrigin {
    let url: URL

    init?(_ url: URL?) {
        guard let url, url.scheme == "http", let port = url.port, (1...65535).contains(port),
              ["127.0.0.1", "localhost"].contains(url.host), url.user == nil, url.password == nil,
              url.query == nil, url.fragment == nil, url.path.isEmpty || url.path == "/" else { return nil }
        self.url = url
    }

    func allows(_ target: URL?) -> Bool {
        guard let target else { return false }
        return target.scheme == url.scheme && target.host == url.host && target.port == url.port
            && target.user == nil && target.password == nil
    }

    static func permitsCredit(_ target: URL, clicked: Bool) -> Bool {
        clicked && ["https://doi.org/10.1371/journal.pone.0141074.s001",
                    "https://doi.org/10.1371/journal.pone.0141074.s002",
                    "https://creativecommons.org/licenses/by/4.0/"].contains(target.absoluteString)
    }
}

@MainActor
final class Workspace: NSObject, NSWindowDelegate, NSToolbarDelegate, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate {
    private let origin: LocalOrigin
    private let session: Session?
    private let web: WKWebView
    private let window: NSWindow
    private weak var home: NSWindow?
    private var loaded = false
    private var downloads = Set<WKDownload>()
    private var checking = false

    init(origin: LocalOrigin, session: Session?, home: NSWindow?) {
        self.origin = origin
        self.session = session
        self.home = home
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        web = WKWebView(frame: .zero, configuration: config)
        let screen = home?.screen?.visibleFrame ?? NSScreen.main?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1300, height: 900)
        let size = NSSize(width: min(1460, screen.width * 0.95), height: min(990, screen.height * 0.93))
        window = NSWindow(contentRect: NSRect(origin: .zero, size: size),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        super.init()
        window.title = "CytotoxicVision"
        window.subtitle = "Connecting to the local workspace…"
        window.minSize = NSSize(width: 840, height: 530)
        window.isReleasedWhenClosed = false
        window.delegate = self
        window.contentView = web
        window.center()
        window.setFrameAutosaveName("CytotoxicVisionWorkspace")
        let toolbar = NSToolbar(identifier: "Workspace")
        toolbar.delegate = self
        toolbar.displayMode = .iconOnly
        window.toolbar = toolbar
        window.toolbarStyle = .unifiedCompact
        window.animationBehavior = NSWorkspace.shared.accessibilityDisplayShouldReduceMotion ? .none : .documentWindow
        web.navigationDelegate = self
        web.uiDelegate = self
        web.allowsBackForwardNavigationGestures = false
    }

    func show() {
        if window.isMiniaturized { window.deminiaturize(nil) }
        NSApp.activate(ignoringOtherApps: true)
        window.makeKeyAndOrderFront(nil)
        window.makeFirstResponder(web)
        home?.orderOut(nil)
        if !loaded && !web.isLoading { connect() }
    }

    func finish() {
        window.delegate = nil
        web.stopLoading()
        window.close()
        home?.makeKeyAndOrderFront(nil)
    }

    @objc private func overview() {
        home?.makeKeyAndOrderFront(nil)
        window.orderOut(nil)
    }

    func windowShouldClose(_ sender: NSWindow) -> Bool {
        overview()
        return false
    }

    func toolbarDefaultItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] {
        var actions = [NSToolbarItem.Identifier("home"), .flexibleSpace, .init("reconnect")]
        if session != nil { actions += [.init("output"), .init("stop")] }
        return actions
    }

    func toolbarAllowedItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] {
        toolbarDefaultItemIdentifiers(toolbar)
    }

    func toolbar(_ toolbar: NSToolbar, itemForItemIdentifier id: NSToolbarItem.Identifier,
                 willBeInsertedIntoToolbar flag: Bool) -> NSToolbarItem? {
        let command: (String, String, Selector)
        switch id.rawValue {
        case "home": command = ("Project chooser", "square.grid.2x2", #selector(overview))
        case "output": command = ("Show output in Finder", "folder", #selector(reveal))
        case "stop": command = ("Stop local session", "stop.circle", #selector(stop))
        case "reconnect": command = ("Reconnect to workspace", "arrow.clockwise", #selector(reconnect))
        default: return nil
        }
        let item = NSToolbarItem(itemIdentifier: id)
        item.label = command.0
        item.toolTip = command.0
        item.image = NSImage(systemSymbolName: command.1, accessibilityDescription: command.0)
        item.target = self
        item.action = command.2
        return item
    }

    @objc private func reveal() { session?.reveal() }
    @objc private func stop() { Launcher.shared.stop() }

    private func connect() {
        loaded = false
        window.subtitle = "Connecting to the local workspace…"
        web.load(URLRequest(url: session?.login ?? origin.url, cachePolicy: .reloadIgnoringLocalCacheData))
    }

    @objc private func reconnect() {
        Task {
            guard await canLeave() else { return }
            if session != nil, !(await healthy()) {
                alert("The local server is offline.", "Open the project chooser to restart the session.").runModal()
                return
            }
            connect()
        }
    }

    private func alert(_ title: String, _ text: String = "") -> NSAlert {
        let alert = NSAlert()
        alert.messageText = title
        alert.informativeText = text
        return alert
    }

    func canLeave() async -> Bool {
        guard !checking else { return false }
        checking = true
        defer { checking = false }
        if !downloads.isEmpty {
            alert("Wait for the export to finish.").runModal()
            return false
        }
        if !loaded { return true }
        // Both front ends register beforeunload guards for unsaved work.
        let script = """
        (() => {
          if (typeof busy !== "undefined" && busy) return "busy";
          return window.dispatchEvent(new Event("beforeunload", {cancelable:true})) ? "ready" : "dirty";
        })()
        """
        let state = try? await web.evaluateJavaScript(script) as? String
        if state == "ready" { return true }
        window.makeKeyAndOrderFront(nil)
        if state == "busy" {
            alert("A task is running.", "Wait for it to finish or cancel it in the workspace first.").runModal()
            return false
        }
        let dialog = alert(state == "dirty" ? "Keep your unsaved edits?" : "The window did not respond.",
                           "Return to the workspace to finish drawing or save changes. Leaving now may discard unsaved work.")
        dialog.addButton(withTitle: "Return to workspace")
        dialog.addButton(withTitle: "Leave without saving").hasDestructiveAction = true
        return dialog.runModal() == .alertSecondButtonReturn
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping @MainActor (WKNavigationActionPolicy) -> Void) {
        guard origin.allows(action.request.url) else {
            decisionHandler(.cancel)
            let clicked = action.navigationType == .linkActivated && action.sourceFrame.isMainFrame
            if let target = action.request.url, LocalOrigin.permitsCredit(target, clicked: clicked) {
                NSWorkspace.shared.open(target)
            }
            return
        }
        if action.shouldPerformDownload { decisionHandler(.download); return }
        guard action.targetFrame?.isMainFrame == true else {
            decisionHandler(.cancel)
            if action.targetFrame == nil { web.load(action.request) }
            return
        }
        if loaded {
            Task { decisionHandler(await canLeave() ? .allow : .cancel) }
        } else {
            decisionHandler(.allow)
        }
    }

    func webView(_ webView: WKWebView, decidePolicyFor response: WKNavigationResponse,
                 decisionHandler: @escaping @MainActor (WKNavigationResponsePolicy) -> Void) {
        guard origin.allows(response.response.url) else { decisionHandler(.cancel); return }
        let http = response.response as? HTTPURLResponse
        let attachment = http?.value(forHTTPHeaderField: "Content-Disposition")?.lowercased().hasPrefix("attachment") == true
        if let status = http?.statusCode, status >= 400 {
            decisionHandler(.cancel)
            window.subtitle = "Local request failed (\(status)). Reconnect or open the project chooser."
        } else {
            decisionHandler(attachment || !response.canShowMIMEType ? .download : .allow)
        }
    }

    func webView(_ webView: WKWebView, didReceive challenge: URLAuthenticationChallenge,
                 completionHandler: @escaping @MainActor (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
        let space = challenge.protectionSpace
        if let session, space.host == origin.url.host, space.port == origin.url.port, space.protocol == "http",
           space.authenticationMethod == NSURLAuthenticationMethodHTTPBasic, challenge.previousFailureCount == 0 {
            completionHandler(.useCredential, URLCredential(user: "cv", password: session.password, persistence: .none))
        } else {
            completionHandler(.cancelAuthenticationChallenge, nil)
        }
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        loaded = true
        window.subtitle = session?.raw?.lastPathComponent ?? (session?.editor == true ? session?.workspace.lastPathComponent : nil)
            ?? (session == nil ? "Local preview" : "Demo")
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        loaded = false
        window.subtitle = "Workspace interrupted. Reconnect to recover saved work."
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        if (error as NSError).code != NSURLErrorCancelled {
            window.subtitle = "Unable to load the workspace. Check Docker or reconnect."
        }
    }

    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
        self.webView(webView, didFailProvisionalNavigation: navigation, withError: error)
    }

    func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping @MainActor () -> Void) {
        alert(message).runModal()
        completionHandler()
    }

    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping @MainActor (Bool) -> Void) {
        let dialog = alert(message)
        dialog.addButton(withTitle: "Cancel")
        dialog.addButton(withTitle: "Continue")
        completionHandler(dialog.runModal() == .alertSecondButtonReturn)
    }

    func webView(_ webView: WKWebView, runJavaScriptTextInputPanelWithPrompt prompt: String, defaultText: String?,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping @MainActor (String?) -> Void) {
        let dialog = alert(prompt)
        let field = NSTextField(string: defaultText ?? "")
        field.frame.size = NSSize(width: 320, height: 24)
        dialog.accessoryView = field
        dialog.window.initialFirstResponder = field
        dialog.addButton(withTitle: "OK")
        dialog.addButton(withTitle: "Cancel")
        completionHandler(dialog.runModal() == .alertFirstButtonReturn ? field.stringValue : nil)
    }

    func webView(_ webView: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) {
        downloads.insert(download)
        download.delegate = self
    }

    func webView(_ webView: WKWebView, navigationResponse: WKNavigationResponse, didBecome download: WKDownload) {
        downloads.insert(download)
        download.delegate = self
    }

    func download(_ download: WKDownload, willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest,
                  decisionHandler: @escaping @MainActor (WKDownload.RedirectPolicy) -> Void) {
        decisionHandler(origin.allows(request.url) ? .allow : .cancel)
    }

    func download(_ download: WKDownload, decideDestinationUsing response: URLResponse, suggestedFilename: String,
                  completionHandler: @escaping @MainActor (URL?) -> Void) {
        let panel = NSSavePanel()
        panel.nameFieldStringValue = (suggestedFilename as NSString).lastPathComponent
        panel.message = "Choose a new filename to preserve earlier exports."
        guard panel.runModal() == .OK, let url = panel.url, !FileManager.default.fileExists(atPath: url.path) else {
            if let url = panel.url, FileManager.default.fileExists(atPath: url.path) {
                alert("Choose a different filename to keep both copies.").runModal()
            }
            downloads.remove(download)
            completionHandler(nil)
            return
        }
        completionHandler(url)
    }

    func downloadDidFinish(_ download: WKDownload) { downloads.remove(download) }

    func download(_ download: WKDownload, didFailWithError error: Error, resumeData: Data?) {
        if downloads.remove(download) != nil { alert("Export failed", error.localizedDescription).runModal() }
    }
}
