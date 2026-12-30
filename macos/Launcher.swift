import AppKit
import CryptoKit
import SwiftUI

private let files = FileManager.default
private let address = URL(string: "http://127.0.0.1:8767")!
private let dockerApp = URL(fileURLWithPath: "/Applications/Docker.app")
private let dockerCLI = dockerApp.appendingPathComponent("Contents/Resources/bin/docker")

struct Issue: LocalizedError {
    let errorDescription: String?
    init(_ text: String) { errorDescription = text }
}

enum Choice {
    case demo
    case experiment(URL)
    case editor(URL)
}

struct Session {
    let root: URL
    let workspace: URL
    let raw: URL?
    let editor: Bool
    let password = UUID().uuidString

    init(_ choice: Choice, root: URL) throws {
        self.root = root
        let local = root.appendingPathComponent("local-data")
        switch choice {
        case .demo:
            workspace = local.appendingPathComponent("docker-demo")
            raw = nil
            editor = false
        case .experiment(let selected):
            let folder = selected.resolvingSymlinksInPath()
            guard !files.fileExists(atPath: folder.appendingPathComponent("project.json").path) else {
                throw Issue("Choose Open mask project for a folder containing project.json.")
            }
            let hash = SHA256.hash(data: Data(folder.path.utf8)).prefix(10).map { String(format: "%02x", $0) }.joined()
            let label = folder.lastPathComponent.prefix(40).map { $0.isLetter || $0.isNumber ? $0 : "-" }
            workspace = local.appendingPathComponent("experiments/\(String(label))-\(hash)")
            guard !workspace.resolvingSymlinksInPath().path.hasPrefix(folder.path + "/"),
                  folder.path != "/", workspace.path != folder.path else {
                throw Issue("Choose an image folder separate from the launcher's output directory.")
            }
            raw = folder
            editor = false
        case .editor(let selected):
            workspace = selected.resolvingSymlinksInPath()
            guard files.fileExists(atPath: workspace.appendingPathComponent("project.json").path) else {
                throw Issue("Select an existing mask project folder containing project.json.")
            }
            raw = nil
            editor = true
        }
    }

    var output: URL {
        editor || raw != nil ? workspace : workspace.appendingPathComponent("nk-demo-analysis")
    }

    @MainActor func reveal() {
        NSWorkspace.shared.open(files.fileExists(atPath: output.path) ? output : workspace)
    }

    var settings: [String: String] {
        ["CV_MODE": editor ? "editor" : "studio", "CV_WORKSPACE": workspace.path,
         "CV_DATA": raw?.path ?? "", "CV_PORT": "8767", "CV_PASSWORD": password]
    }

    var login: URL {
        address.appendingPathComponent("login").appendingPathComponent(password)
    }

    func docker(_ args: [String]) async throws {
        try await Task.detached {
            let process = Process()
            let home = files.homeDirectoryForCurrentUser.path
            let socket = "\(home)/.docker/run/docker.sock"
            let endpoint = files.fileExists(atPath: socket) ? socket : "/var/run/docker.sock"
            process.executableURL = dockerCLI
            process.currentDirectoryURL = root
            process.arguments = ["--host", "unix://" + endpoint] + args
            process.environment = settings.merging([
                "PATH": "\(dockerCLI.deletingLastPathComponent().path):/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin",
                "HOME": home, "USER": NSUserName()
            ]) { value, _ in value }
            let pipe = Pipe()
            process.standardOutput = pipe
            process.standardError = pipe
            try process.run()
            let log = pipe.fileHandleForReading.readDataToEndOfFile()
            process.waitUntilExit()
            if process.terminationStatus != 0 {
                let message = String(decoding: log, as: UTF8.self).replacingOccurrences(of: password, with: "[redacted]")
                throw Issue("Docker could not complete this request.\n" + message.suffix(1600))
            }
        }.value
    }

    func compose(_ args: [String]) async throws {
        try await docker(["compose", "-f", "compose.yaml", "-p", "cytotoxicvision-desktop"] + args + ["studio"])
    }

    func waitForDocker() async throws {
        let deadline = Date().addingTimeInterval(120)
        repeat {
            do {
                try await docker(["info", "--format", "{{.ServerVersion}}"])
                return
            } catch {
                if Date() >= deadline { throw error }
                try await Task.sleep(nanoseconds: 2_000_000_000)
            }
        } while true
    }
}

func healthy() async -> Bool {
    let request = URLRequest(url: address.appendingPathComponent("healthz"),
                             cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 3)
    guard let (data, response) = try? await URLSession.shared.data(for: request),
          (response as? HTTPURLResponse)?.statusCode == 200,
          let reply = try? JSONDecoder().decode([String: Bool].self, from: data) else { return false }
    return reply["ok"] == true
}

@MainActor
final class Launcher: ObservableObject {
    static let shared = Launcher()
    @Published var message = "Choose a local folder or start the tutorial."
    @Published var busy = false
    @Published var session: Session?
    @Published var workspace: Workspace?
    @Published var error: String?
    private var previewStarted = false
    var preview: Bool { CommandLine.arguments.contains("--preview-url") }

    func enterPreview() {
        let args = CommandLine.arguments
        guard !previewStarted, let i = args.firstIndex(of: "--preview-url") else { return }
        previewStarted = true
        guard i + 1 < args.count, let origin = LocalOrigin(URL(string: args[i + 1])) else {
            error = "Choose a local preview URL such as http://127.0.0.1:8767/."
            return
        }
        message = "Local preview uses an independently managed server."
        present(origin, nil)
    }

    private func present(_ origin: LocalOrigin, _ next: Session?) {
        let home = NSApp.windows.first(where: { $0.title == "CytotoxicVision" }) ?? NSApp.keyWindow
        workspace = Workspace(origin: origin, session: next, home: home)
        workspace?.show()
    }

    private func confirm(_ title: String, _ action: String) -> Bool {
        let prompt = NSAlert()
        prompt.messageText = title
        prompt.informativeText = "Save edits and finish active jobs first. Saved projects stay on disk."
        prompt.addButton(withTitle: "Cancel")
        prompt.addButton(withTitle: action)
        return prompt.runModal() == .alertSecondButtonReturn
    }

    func choose(editor: Bool) {
        let picker = NSOpenPanel()
        picker.title = editor ? "Select a mask project containing project.json" : "Select the raw image folder"
        picker.canChooseDirectories = true
        picker.canChooseFiles = false
        picker.canCreateDirectories = false
        picker.allowsMultipleSelection = false
        if picker.runModal() == .OK, let folder = picker.url {
            start(editor ? .editor(folder) : .experiment(folder))
        }
    }

    func start(_ choice: Choice) {
        guard !busy, !preview else { return }
        busy = true
        Task {
            defer { busy = false }
            do {
                let root = Bundle.main.bundleURL.deletingLastPathComponent().deletingLastPathComponent()
                guard files.fileExists(atPath: root.appendingPathComponent("compose.yaml").path) else {
                    throw Issue("Keep CytotoxicVision.app in the repository’s local-data folder.")
                }
                guard files.isExecutableFile(atPath: dockerCLI.path) else {
                    throw Issue("Install Docker Desktop in Applications, then try again.")
                }
                let next = try Session(choice, root: root)
                if await healthy(), !confirm("Replace the running CytotoxicVision session?", "Replace") { return }
                if let workspace, !(await workspace.canLeave()) { return }
                if !next.editor {
                    try files.createDirectory(at: next.workspace, withIntermediateDirectories: true)
                }
                workspace?.finish()
                workspace = nil
                session = next
                message = "Waiting for Docker Desktop. Complete any prompts in Docker."
                if NSRunningApplication.runningApplications(withBundleIdentifier: "com.docker.docker").isEmpty {
                    let config = NSWorkspace.OpenConfiguration()
                    config.activates = false
                    _ = try await NSWorkspace.shared.openApplication(at: dockerApp, configuration: config)
                }
                try await next.waitForDocker()
                message = "Preparing the local image. The first build downloads dependencies and can take several minutes."
                try await next.compose(["up", "--build", "--detach", "--wait", "--wait-timeout", "180"])
                guard await healthy() else {
                    throw Issue("The container started but its health check failed. Check the studio logs in Docker Desktop.")
                }
                message = "Your session is running locally. Stop it here when you finish."
                present(LocalOrigin(address)!, next)
            } catch {
                message = "Unable to start. Check the details and try again."
                self.error = error.localizedDescription
            }
        }
    }

    func stop() {
        guard !busy, !preview, let current = session else { return }
        busy = true
        Task {
            defer { busy = false }
            if let workspace, !(await workspace.canLeave()) { return }
            guard confirm("Stop the local session?", "Stop") else { return }
            message = "Stopping the local server…"
            workspace?.finish()
            workspace = nil
            do {
                try await current.compose(["stop"])
                message = "Server stopped. Your project files and cached models are preserved."
            } catch {
                message = "Could not stop the server. Check Docker Desktop."
                self.error = error.localizedDescription
            }
        }
    }
}

final class AppDelegate: NSObject, NSApplicationDelegate {
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        let launcher = Launcher.shared
        guard !launcher.busy else { return .terminateCancel }
        guard let workspace = launcher.workspace else { return .terminateNow }
        Task { sender.reply(toApplicationShouldTerminate: await workspace.canLeave()) }
        return .terminateLater
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        if !flag, let workspace = Launcher.shared.workspace {
            workspace.show()
            return false
        }
        return true
    }
}

struct Home: View {
    @ObservedObject private var launcher = Launcher.shared
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        VStack(alignment: .leading, spacing: 20) {
            HStack(spacing: 14) {
                Image(nsImage: NSApplication.shared.applicationIconImage).resizable().frame(width: 64, height: 64)
                VStack(alignment: .leading, spacing: 4) {
                    Text("CytotoxicVision").font(.largeTitle.bold())
                    Text("Segmentation, tracking and interactions").foregroundStyle(.secondary)
                }
            }
            if !launcher.preview {
                HStack {
                    Button("Open experiment…") { launcher.choose(editor: false) }.buttonStyle(.borderedProminent)
                    Button("Open mask project…") { launcher.choose(editor: true) }
                    Button("Try demo") { launcher.start(.demo) }
                }.controlSize(.large)
                Label("Try demo opens the NK cell tutorial.", systemImage: "graduationcap")
                    .font(.callout)
                Text("Experiment images open read-only. Analysis is saved separately. For existing mask projects, the editor saves your corrections in that project.")
                    .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }
            Divider()
            HStack {
                if launcher.busy { ProgressView().controlSize(.small) }
                Text(launcher.message).fixedSize(horizontal: false, vertical: true)
            }
            if let session = launcher.session {
                Text(session.output.path).font(.caption.monospaced()).textSelection(.enabled)
                    .lineLimit(2).truncationMode(.middle).foregroundStyle(.secondary)
            }
            HStack {
                if let session = launcher.session {
                    Button("Show output") { session.reveal() }
                    Button("Stop") { launcher.stop() }
                }
                Spacer()
                if let workspace = launcher.workspace {
                    Button("Resume workspace") { workspace.show() }.buttonStyle(.borderedProminent)
                }
            }
        }
        .frame(width: 500, alignment: .leading).padding(26)
        .animation(reduceMotion ? nil : .easeInOut(duration: 0.18), value: launcher.busy)
        .disabled(launcher.busy)
        .task { await Task.yield(); launcher.enterPreview() }
        .alert("CytotoxicVision", isPresented: Binding(get: { launcher.error != nil }, set: { _ in launcher.error = nil })) {
            Button("OK") {}
        } message: {
            Text(launcher.error ?? "")
        }
    }
}

struct LauncherApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var appDelegate
    var body: some Scene {
        Window("CytotoxicVision", id: "home") { Home() }
            .windowResizability(.contentSize)
    }
}

@main
enum Entry {
    @MainActor static func main() {
        if CommandLine.arguments.contains("--self-test") {
            do {
                let root = Bundle.main.bundleURL.deletingLastPathComponent().deletingLastPathComponent()
                let demo = try Session(.demo, root: root)
                let example = root.appendingPathComponent("examples/Raw images")
                let experiment = try Session(.experiment(example), root: root)
                let repeatRun = try Session(.experiment(example), root: root)
                let licence = URL(string: "https://creativecommons.org/licenses/by/4.0/")!
                let movies = ["s001", "s002"].map { URL(string: "https://doi.org/10.1371/journal.pone.0141074.\($0)")! }
                if CommandLine.arguments.count == 3 {
                    let folder = URL(fileURLWithPath: CommandLine.arguments[2]).resolvingSymlinksInPath()
                    let editor = try Session(.editor(folder), root: root)
                    guard editor.settings["CV_MODE"] == "editor", editor.settings["CV_DATA"] == "",
                          editor.output == folder, editor.settings["CV_WORKSPACE"] == folder.path else {
                        throw Issue("Editor project selection failed.")
                    }
                }
                guard let origin = LocalOrigin(address), origin.allows(demo.login),
                      demo.output.lastPathComponent == "nk-demo-analysis",
                      (movies + [licence]).allSatisfy({ LocalOrigin.permitsCredit($0, clicked: true) }),
                      !LocalOrigin.permitsCredit(licence, clicked: false),
                      !LocalOrigin.permitsCredit(licence.appendingPathComponent("other"), clicked: true),
                      origin.allows(address.appendingPathComponent("editor/demo")),
                      !origin.allows(URL(string: "http://127.0.0.1:8766/")),
                      !origin.allows(URL(string: "http://127.0.0.1:8767@elsewhere.invalid/")),
                      !origin.allows(URL(string: "file:///tmp/")),
                      LocalOrigin(URL(string: "https://example.invalid/")) == nil,
                      LocalOrigin(URL(string: "http://127.0.0.1:8767/login/abc")) == nil,
                      files.fileExists(atPath: root.appendingPathComponent("compose.yaml").path),
                      demo.settings["CV_MODE"] == "studio", demo.settings["CV_DATA"] == "",
                      demo.workspace != experiment.workspace, experiment.workspace == repeatRun.workspace,
                      experiment.password != repeatRun.password, experiment.password.count >= 16,
                      experiment.settings["CV_DATA"] == example.path,
                      experiment.login.absoluteString == "http://127.0.0.1:8767/login/" + experiment.password else {
                    throw Issue("Launcher self-test failed.")
                }
                print("Launcher paths, navigation, session token and environment verified. Docker was not started.")
                exit(0)
            } catch {
                print(error.localizedDescription)
                exit(1)
            }
        }
        LauncherApp.main()
    }
}

