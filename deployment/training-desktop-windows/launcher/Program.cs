using System.Diagnostics;
using System.Drawing;
using System.Net.Sockets;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Windows.Forms;

namespace HiddenOasisTraining;

internal static class Program
{
    [STAThread]
    static void Main()
    {
        ApplicationConfiguration.Initialize();
        Application.Run(new TrainingWindow());
    }
}

internal sealed class TrainingWindow : Form
{
    readonly Button start = new() { Text = "Start training", Width = 170, Height = 44 };
    readonly Button stop = new() { Text = "Stop", Width = 95, Height = 44, Enabled = false };
    readonly Button browser = new() { Text = "Open training", Width = 155, Height = 38, Enabled = false };
    readonly Button accounts = new() { Text = "Trainer accounts", Width = 155, Height = 38, Enabled = false };
    readonly Button logs = new() { Text = "Training logs", Width = 155, Height = 38 };
    readonly Label status = new() { Text = "Not running", AutoSize = false, Width = 600, Height = 32 };
    readonly Label guidance = new()
    {
        Text = "TRAINING ONLY  •  Made-up guest and work records  •  Saved on this computer",
        AutoSize = false, Width = 600, Height = 45
    };
    readonly HttpClient client = new() { Timeout = TimeSpan.FromSeconds(3) };
    readonly string dataRoot = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
        "HiddenOasis", "OperationsTraining");
    Process? initializer;
    Process? backend;
    Process? frontend;
    bool starting;
    bool closing;
    bool cancelled;

    string BrowserUrl => "http://127.0.0.1:3401/training";

    public TrainingWindow()
    {
        Text = "Hidden Oasis • Staff Training";
        Width = 650; Height = 340;
        StartPosition = FormStartPosition.CenterScreen;
        MinimumSize = new Size(610, 320);
        MaximumSize = new Size(850, 440);
        BackColor = Color.FromArgb(247, 250, 248);
        Font = new Font("Segoe UI", 10);

        var title = new Label {
            Text = "Hidden Oasis", Font = new Font("Segoe UI Semibold", 24),
            ForeColor = Color.FromArgb(25, 65, 52), AutoSize = false,
            Location = new Point(26, 18), Size = new Size(560, 45)
        };
        var subtitle = new Label {
            Text = "STAFF TRAINING",
            Font = new Font("Segoe UI Semibold", 10),
            ForeColor = Color.FromArgb(80, 106, 95),
            Location = new Point(30, 67), Size = new Size(580, 26)
        };
        guidance.ForeColor = Color.FromArgb(79, 96, 86);
        guidance.Location = new Point(30, 104);
        status.ForeColor = Color.FromArgb(40, 75, 60);
        status.Location = new Point(30, 154);
        start.Location = new Point(30, 195);
        stop.Location = new Point(213, 195);
        browser.Location = new Point(325, 198);
        accounts.Location = new Point(30, 252);
        logs.Location = new Point(205, 252);
        start.BackColor = Color.FromArgb(31, 92, 70);
        start.ForeColor = Color.White; start.FlatStyle = FlatStyle.Flat;
        stop.FlatStyle = FlatStyle.Flat;
        browser.FlatStyle = FlatStyle.Flat;
        accounts.FlatStyle = FlatStyle.Flat;
        logs.FlatStyle = FlatStyle.Flat;
        Controls.AddRange(new Control[] { title, subtitle, guidance, status, start, stop, browser, accounts, logs });
        start.Click += async (_, _) => await StartTraining();
        stop.Click += (_, _) => StopTraining();
        browser.Click += (_, _) => OpenBrowser();
        accounts.Click += (_, _) => OpenAccounts();
        logs.Click += (_, _) => OpenLogs();
        Shown += async (_, _) => await StartTraining();
        FormClosing += (_, _) => { closing = true; StopTraining(); };
    }

    static bool PortTaken(int port)
    {
        try
        {
            using var tcp = new TcpClient();
            var result = tcp.BeginConnect("127.0.0.1", port, null, null);
            if (!result.AsyncWaitHandle.WaitOne(180)) return false;
            tcp.EndConnect(result);
            return true;
        }
        catch { return false; }
    }

    static string NewSecret()
    {
        return Convert.ToBase64String(RandomNumberGenerator.GetBytes(48))
            .TrimEnd('=').Replace('+', '-').Replace('/', '_');
    }

    sealed class Settings
    {
        public string SessionSecret { get; set; } = "";
        public string IntegrationKey { get; set; } = "";
    }

    Settings LoadSettings()
    {
        var folder = Path.Combine(dataRoot, "private");
        Directory.CreateDirectory(folder);
        var path = Path.Combine(folder, "desktop-settings.json");
        if (File.Exists(path))
        {
            var read = JsonSerializer.Deserialize<Settings>(File.ReadAllText(path))
                ?? throw new Exception("Invalid training settings");
            if (read.SessionSecret.Length < 48 || read.IntegrationKey.Length < 48)
                throw new Exception("Stored training secrets are invalid; contact the trainer.");
            return read;
        }
        var settings = new Settings { SessionSecret = NewSecret(), IntegrationKey = NewSecret() };
        using (var file = new FileStream(path, FileMode.CreateNew, FileAccess.Write, FileShare.None))
            JsonSerializer.Serialize(file, settings);
        return settings;
    }

    void SetStatus(string value) { if (!closing) status.Text = value; }

    Process Launch(string exe, string arguments, string workDir,
                   IDictionary<string, string> env, string logName)
    {
        if (!File.Exists(exe))
            throw new FileNotFoundException("Training runtime is missing", exe);
        var p = new Process();
        p.StartInfo = new ProcessStartInfo {
            FileName = exe, Arguments = arguments,
            WorkingDirectory = workDir, UseShellExecute = false,
            CreateNoWindow = true, RedirectStandardOutput = true,
            RedirectStandardError = true
        };
        foreach (var item in env) p.StartInfo.Environment[item.Key] = item.Value;
        var logs = Path.Combine(dataRoot, "logs");
        Directory.CreateDirectory(logs);
        var logPath = Path.Combine(logs, logName);
        p.OutputDataReceived += (_, e) => AppendSafe(logPath, e.Data);
        p.ErrorDataReceived += (_, e) => AppendSafe(logPath, e.Data);
        p.Start();
        p.BeginOutputReadLine(); p.BeginErrorReadLine();
        return p;
    }

    static void AppendSafe(string path, string? line)
    {
        if (line is null) return;
        try { File.AppendAllText(path, line + Environment.NewLine, Encoding.UTF8); } catch { }
    }

    string ApiExe => Path.Combine(AppContext.BaseDirectory, "backend", "training-api", "training-api.exe");
    string NodeExe => Path.Combine(AppContext.BaseDirectory, "runtime", "node.exe");
    string FrontendDir => Path.Combine(AppContext.BaseDirectory, "frontend", "standalone");

    Dictionary<string, string> Env(Settings config) => new() {
        ["ENVIRONMENT"] = "local",
        ["ALLOW_DEMO_SEED"] = "false",
        ["ALLOW_DEFAULT_ADMIN_BOOTSTRAP"] = "false",
        ["TRAINING_STATE_DIR"] = dataRoot,
        ["DATABASE_URL"] = "sqlite:///" + Path.Combine(dataRoot, "data", "operations_training_demo_desktop.sqlite").Replace('\\','/'),
        ["UPLOAD_DIR"] = Path.Combine(dataRoot, "uploads"),
        ["SESSION_SECRET"] = config.SessionSecret,
        ["INTEGRATION_API_KEY"] = config.IntegrationKey,
        ["ALLOWED_HOSTS"] = "127.0.0.1,localhost",
        ["ALLOWED_ORIGINS"] = "http://127.0.0.1:3401,http://localhost:3401",
        ["FORCE_HTTPS"] = "false",
        ["EXPOSE_API_DOCS"] = "false",
        ["TRUST_PROXY_HEADERS"] = "false",
        ["NEXT_TELEMETRY_DISABLED"] = "1",
        ["RELEASE_SHA"] = "desktop-training"
    };

    async Task StartTraining()
    {
        if (starting || backend is { HasExited: false } || frontend is { HasExited: false }) return;
        if (PortTaken(3401) || PortTaken(8401))
        {
            MessageBox.Show("Close the other training window, then try again.\n\nNothing was changed.",
                "Training cannot start", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            return;
        }
        starting = true; cancelled = false;
        start.Enabled = false; stop.Enabled = true; stop.Text = "Cancel setup";
        try
        {
            Directory.CreateDirectory(dataRoot);
            Directory.CreateDirectory(Path.Combine(dataRoot, "data"));
            Directory.CreateDirectory(Path.Combine(dataRoot, "uploads"));
            Directory.CreateDirectory(Path.Combine(dataRoot, "private"));
            var config = LoadSettings();
            var env = Env(config);
            SetStatus("Getting your practice ready...");
            // Track first-launch initialization as a child process, too.
            // Closing the desktop window must cancel it rather than allowing
            // an invisible demo seeder to keep running after the app exits.
            initializer = Launch(ApiExe, "init", Path.GetDirectoryName(ApiExe)!, env, "init.log");
            try
            {
                using var timeout = new CancellationTokenSource(TimeSpan.FromMinutes(3));
                await initializer.WaitForExitAsync(timeout.Token);
                if (closing || cancelled) return;
                if (initializer.ExitCode != 0)
                    throw new Exception("Could not prepare your practice. Ask your trainer for help.");
            }
            finally
            {
                try { initializer?.Dispose(); } catch { }
                initializer = null;
            }
            if (closing || cancelled) return;
            SetStatus("Starting the practice app...");
            backend = Launch(ApiExe, "serve", Path.GetDirectoryName(ApiExe)!, env, "backend.log");
            // Next.js standalone server has the proxy destination baked into its build.
            env["HOSTNAME"] = "127.0.0.1";
            env["PORT"] = "3401";
            env["NODE_ENV"] = "production";
            env["NEXT_PUBLIC_TRAINING_MODE"] = "true";
            SetStatus("Opening the training website...");
            frontend = Launch(NodeExe, "server.js", FrontendDir, env, "frontend.log");
            var healthy = false;
            for (var attempt = 0; attempt < 70; attempt++)
            {
                await Task.Delay(1000);
                if (closing || cancelled) return;
                if (backend.HasExited || frontend.HasExited)
                    throw new Exception("Training stopped unexpectedly. See the training logs.");
                try
                {
                    var response = await client.GetAsync("http://127.0.0.1:3401/api/readyz");
                    if (response.IsSuccessStatusCode)
                    {
                        var json = await response.Content.ReadAsStringAsync();
                        if (json.Contains("\"ready\":true") || json.Contains("\"ready\": true"))
                        { healthy = true; break; }
                    }
                }
                catch { /* services may still be starting */ }
            }
            if (!healthy) throw new Exception("Training could not open. Try again or ask your trainer for help.");
            stop.Enabled = true; stop.Text = "Stop";
            browser.Enabled = true; accounts.Enabled = true;
            SetStatus("Training is open • Your practice is saved");
            OpenBrowser();
        }
        catch (Exception exc)
        {
            if (cancelled || closing) { StopTraining(); return; }
            StopTraining();
            SetStatus("Could not start • Click Training logs for help.");
            if (!closing) MessageBox.Show(exc.Message + "\n\nTraining logs: " + Path.Combine(dataRoot,"logs"),
                "Training startup failed", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
        finally { starting = false; if (!closing) start.Enabled = true; }
    }

    void OpenBrowser()
    {
        try { Process.Start(new ProcessStartInfo(BrowserUrl) { UseShellExecute = true }); }
        catch { MessageBox.Show("Open " + BrowserUrl + " in your web browser."); }
    }

    string? PackageGroup()
    {
        var marker = Path.Combine(dataRoot, "approved-media", "role-package.json");
        var expected = Environment.GetEnvironmentVariable("HO_TRAINING_ROLE_GROUP");
        if (!File.Exists(marker)) return string.IsNullOrEmpty(expected) ? null : "blocked";
        try
        {
            if ((File.GetAttributes(marker) & FileAttributes.ReparsePoint) != 0) return "blocked";
            using var doc = JsonDocument.Parse(File.ReadAllText(marker));
            var group = doc.RootElement.GetProperty("group").GetString();
            return (group is "staff" or "manager") && (string.IsNullOrEmpty(expected) || expected == group) ? group : "blocked";
        }
        catch { return "blocked"; }
    }

    void OpenAccounts()
    {
        var folder = Path.Combine(dataRoot, "private", "accounts");
        var path = Path.Combine(folder, "PRIVATE_TRAINER_ACCOUNTS.txt");
        var group = PackageGroup();
        if (group == "blocked")
        {
            MessageBox.Show("The role training package is not valid. Ask your trainer.");
            return;
        }
        if (group != null)
        {
            var roster = Path.Combine(folder, "PRIVATE_training_accounts.json");
            try
            {
                using var doc = JsonDocument.Parse(File.ReadAllText(roster));
                var lines = new List<string> { "FICTIONAL TRAINING ACCOUNTS", "Trainer only: use your assigned practice login.", "" };
                foreach (var account in doc.RootElement.GetProperty("accounts").EnumerateArray())
                {
                    var role = account.GetProperty("role").GetString();
                    if (group == "staff" ? role != "staff" : role is not ("manager" or "supervisor" or "lead")) continue;
                    lines.Add(account.GetProperty("name").GetString() + " (" + role + ")");
                    lines.Add("Username: " + account.GetProperty("email").GetString());
                    lines.Add("Practice password: " + account.GetProperty("password").GetString());
                    lines.Add("");
                }
                path = Path.Combine(folder, "PRIVATE_" + group + "_TRAINER_ACCOUNTS.txt");
                File.WriteAllLines(path, lines);
            }
            catch { MessageBox.Show("The assigned training accounts are not ready. Ask your trainer."); return; }
        }
        if (!File.Exists(path))
        {
            MessageBox.Show("Training accounts are not ready yet.");
            return;
        }
        MessageBox.Show("Trainers only: give each employee only their own practice login.",
            "Trainer account access", MessageBoxButtons.OK, MessageBoxIcon.Information);
        try { Process.Start(new ProcessStartInfo("notepad.exe", "\"" + path + "\"") { UseShellExecute = true }); }
        catch { MessageBox.Show("Open this private file: " + path); }
    }

    void OpenLogs()
    {
        var folder = Path.Combine(dataRoot, "logs");
        try
        {
            Directory.CreateDirectory(folder);
            Process.Start(new ProcessStartInfo(folder) { UseShellExecute = true });
        }
        catch
        {
            MessageBox.Show("Training logs folder: " + folder);
        }
    }

    void StopTraining()
    {
        cancelled = true;
        foreach (var p in new[] { initializer, frontend, backend })
        {
            if (p is null) continue;
            try
            {
                if (!p.HasExited)
                {
                    p.Kill(entireProcessTree: true);
                    // Ensure a cancelled first-launch writer has exited before
                    // the next startup can quarantine or migrate SQLite.
                    p.WaitForExit(3000);
                }
                p.Dispose();
            }
            catch { }
        }
        initializer = null; frontend = null; backend = null;
        if (closing) return;
        stop.Enabled = false; stop.Text = "Stop";
        browser.Enabled = false; accounts.Enabled = false;
        status.Text = "Stopped • Your practice is saved";
    }
}
