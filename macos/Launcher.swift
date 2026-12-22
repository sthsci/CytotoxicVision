import AppKit
import CryptoKit
import SwiftUI

private let files = FileManager.default
private let address = URL(string: "http://127.0.0.1:8765")!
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
        editor || raw != nil ? workspace : workspace.appendingPathComponent("demo-analysis")
    }

    var settings: [String: String] {
        ["CV_MODE": editor ? "editor" : "studio", "CV_WORKSPACE": workspace.path,
         "CV_DATA": raw?.path ?? "", "CV_PORT": "8765", "CV_PASSWORD": password]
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
        try await docker(["compose", "-f", "compose.yaml", "-p", "cytotoxicvision-launcher"] + args + ["studio"])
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

private func healthy() async -> Bool {
    let request = URLRequest(url: address.appendingPathComponent("healthz"),
                             cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 3)
    guard let (data, response) = try? await URLSession.shared.data(for: request),
          (response as? HTTPURLResponse)?.statusCode == 200,
          let reply = try? JSONDecoder().decode([String: Bool].self, from: data) else { return false }
    return reply["ok"] == true
}

@MainActor
final class Launcher: ObservableObject {
    @Published var message = "Choose a local dataset. The first build can take several minutes."
    @Published var busy = false
    @Published var session: Session?
    @Published var online = false
    @Published var error: String?

    private func confirm(_ title: String, _ action: String) -> Bool {
        let prompt = NSAlert()
        prompt.messageText = title
        prompt.informativeText = "Save edits and wait for active jobs to finish first. Saved projects stay on disk."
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
        guard !busy else { return }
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
                if !next.editor {
                    try files.createDirectory(at: next.workspace, withIntermediateDirectories: true)
                }
                session = next
                online = false
                message = "Waiting for Docker Desktop. Complete any prompts in Docker."
                if NSRunningApplication.runningApplications(withBundleIdentifier: "com.docker.docker").isEmpty {
                    let config = NSWorkspace.OpenConfiguration()
                    config.activates = false
                    _ = try await NSWorkspace.shared.openApplication(at: dockerApp, configuration: config)
                }
                try await next.waitForDocker()
                message = "Building and starting the local image. The first build downloads dependencies."
                try await next.compose(["up", "--build", "--detach", "--wait", "--wait-timeout", "180"])
                guard await healthy() else {
                    throw Issue("The container started but its health check failed. Check the studio logs in Docker Desktop.")
                }
                online = true
                message = "Running on this Mac. Stop the session here when you finish. Closing this window leaves Docker running."
                try await openBrowser()
            } catch {
                message = online ? "Ready. Open the browser to continue." : "Unable to start. Check the details and try again."
                self.error = error.localizedDescription
            }
        }
    }

    func openBrowser() async throws {
        guard let current = session, online, await healthy() else {
            throw Issue("The server is unavailable. Start a new session.")
        }
        guard NSWorkspace.shared.open(current.login) else {
            throw Issue("macOS could not open your default browser.")
        }
    }

    func stop() {
        guard !busy, let current = session, confirm("Stop the local session?", "Stop") else { return }
        busy = true
        message = "Stopping the local server…"
        Task {
            defer { busy = false }
            do {
                try await current.compose(["stop"])
                online = false
                message = "Server stopped. Your project files and cached models are preserved."
            } catch {
                message = "Could not stop the server. Check Docker Desktop."
                self.error = error.localizedDescription
            }
        }
    }
}

struct Home: View {
    @StateObject private var launcher = Launcher()

    var body: some View {
        VStack(alignment: .leading, spacing: 20) {
            HStack(spacing: 14) {
                Image(nsImage: NSApplication.shared.applicationIconImage).resizable().frame(width: 64, height: 64)
                VStack(alignment: .leading, spacing: 4) {
                    Text("CytotoxicVision").font(.largeTitle.bold())
                    Text("Microscopy studio and mask editor").foregroundStyle(.secondary)
                }
            }
            HStack {
                Button("Open experiment…") { launcher.choose(editor: false) }.buttonStyle(.borderedProminent)
                Button("Open mask project…") { launcher.choose(editor: true) }
                Button("Try demo") { launcher.start(.demo) }
            }.controlSize(.large)
            Text("Experiment images open read-only. Analysis is saved separately. For existing mask projects, the editor saves your corrections in that project.")
                .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            Divider()
            HStack {
                if launcher.busy { ProgressView().controlSize(.small) }
                Text(launcher.message).fixedSize(horizontal: false, vertical: true)
            }
            if let session = launcher.session {
                Text(session.output.path).font(.caption.monospaced()).textSelection(.enabled)
                    .lineLimit(2).truncationMode(.middle).foregroundStyle(.secondary)
                HStack {
                    Button("Show output") {
                        NSWorkspace.shared.open(files.fileExists(atPath: session.output.path) ? session.output : session.workspace)
                    }
                    Spacer()
                    Button("Open browser") {
                        Task {
                            do { try await launcher.openBrowser() }
                            catch { launcher.error = error.localizedDescription }
                        }
                    }.disabled(!launcher.online)
                    Button("Stop") { launcher.stop() }
                }
            }
        }
        .frame(width: 500, alignment: .leading).padding(26)
        .disabled(launcher.busy)
        .alert("CytotoxicVision", isPresented: Binding(get: { launcher.error != nil }, set: { _ in launcher.error = nil })) {
            Button("OK") {}
        } message: {
            Text(launcher.error ?? "")
        }
    }
}

struct LauncherApp: App {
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
                if CommandLine.arguments.count == 3 {
                    let folder = URL(fileURLWithPath: CommandLine.arguments[2]).resolvingSymlinksInPath()
                    let editor = try Session(.editor(folder), root: root)
                    guard editor.settings["CV_MODE"] == "editor", editor.settings["CV_DATA"] == "",
                          editor.output == folder, editor.settings["CV_WORKSPACE"] == folder.path else {
                        throw Issue("Editor project selection failed.")
                    }
                }
                guard files.fileExists(atPath: root.appendingPathComponent("compose.yaml").path),
                      demo.settings["CV_MODE"] == "studio", demo.settings["CV_DATA"] == "",
                      demo.workspace != experiment.workspace, experiment.workspace == repeatRun.workspace,
                      experiment.password != repeatRun.password, experiment.password.count >= 16,
                      experiment.settings["CV_DATA"] == example.path,
                      experiment.login.absoluteString == "http://127.0.0.1:8765/login/" + experiment.password else {
                    throw Issue("Launcher self-test failed.")
                }
                print("Launcher paths, session token and environment verified. Docker was not started.")
                exit(0)
            } catch {
                print(error.localizedDescription)
                exit(1)
            }
        }
        LauncherApp.main()
    }
}
